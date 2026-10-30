/* Beer ASR stream integrity regression tests. No real device is used. */
#include <assert.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#define idevice_connection_send mock_connection_send
#include "../src/asr.c"

static unsigned char received[1024*1024];
static size_t used;
static unsigned calls;
static int mode;

void error(const char *format, ...) {
    va_list ap;va_start(ap,format);vfprintf(stderr,format,ap);va_end(ap);
}

idevice_error_t mock_connection_send(idevice_connection_t connection,const char *data,uint32_t length,uint32_t *sent) {
    (void)connection;calls++;*sent=0;
    if(mode==3)return IDEVICE_E_UNKNOWN_ERROR;
    if(mode==4 || (mode==2 && calls==1))return IDEVICE_E_SUCCESS;
    uint32_t n=length>32768?32768:length;
    assert(used+n<=sizeof(received));memcpy(received+used,data,n);used+=n;*sent=n;
    return IDEVICE_E_SUCCESS;
}

int main(void) {
    char path[]="/tmp/beer-asr-test-XXXXXX";
    int fd=mkstemp(path);assert(fd>=0);
    size_t length=ASR_PAYLOAD_CHUNK_SIZE*3+37;
    unsigned char *source=malloc(length);assert(source);
    for(size_t i=0;i<length;i++)source[i]=(unsigned char)(i*17+i/257);
    assert(write(fd,source,length)==(ssize_t)length);close(fd);
    for(int checksum=0;checksum<=1;checksum++)for(mode=1;mode<=4;mode++) {
        used=calls=0;struct asr_client client={0};client.checksum_chunks=checksum;
        int result=asr_send_payload(&client,path);
        if(mode>=3) {
            assert(result<0 && used==0);
            assert(calls==(mode==3?1:4));
        } else {
            assert(result==0);size_t position=0;
            for(size_t off=0;off<length;off+=ASR_PAYLOAD_CHUNK_SIZE) {
                size_t n=length-off;if(n>ASR_PAYLOAD_CHUNK_SIZE)n=ASR_PAYLOAD_CHUNK_SIZE;
                assert(memcmp(received+position,source+off,n)==0);position+=n;
                if(checksum) {
                    unsigned char sha[20];SHA1(source+off,n,sha);
                    assert(memcmp(received+position,sha,sizeof(sha))==0);position+=sizeof(sha);
                }
            }
            assert(used==position);
        }
        printf("PASS checksum=%d transport_mode=%d calls=%u bytes=%zu\n",checksum,mode,calls,used);
    }
    unlink(path);free(source);puts("ASR_STREAM_INTEGRITY_PASS: 8 cases");return 0;
}
