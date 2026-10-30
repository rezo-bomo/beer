// Compiled as an ARM64 iOS executable. Rendering calls resolve to Beer guest Metal.
#import <Metal/Metal.h>
#include "guest_platform.h"
#include "shader_source.h"
static int guest_console=1;
struct GuestSigaction {void (*handler)(int,void *,void *);unsigned mask;int flags;};
extern int sigaction(int,const struct GuestSigaction *,struct GuestSigaction *);
static void fault(int sig,void *info,void *context) {
    (void)info;const unsigned char *mc=*(const unsigned char **)((const char*)context+48);
    char text[512];int n=snprintf(text,sizeof(text),"\nBEER_GUEST_FAULT signal=%d pc=%llx lr=%llx far=%llx x0=%llx x1=%llx\n",sig,
        *(const unsigned long long*)(mc+272),*(const unsigned long long*)(mc+256),*(const unsigned long long*)mc,
        *(const unsigned long long*)(mc+16),*(const unsigned long long*)(mc+24));
    write(guest_console,text,(size_t)n);exit(1);
}

int main(void) {
    sleep(15);
    int fd=open("/dev/console",2);if(fd<0)return 1;
    guest_console=fd;struct GuestSigaction sa={fault,0,0x40};sigaction(11,&sa,NULL);sigaction(10,&sa,NULL);
    unsigned char termios_storage[128];
    if(tcgetattr(fd,termios_storage)==0){cfmakeraw(termios_storage);tcsetattr(fd,0,termios_storage);}
    BeerGuestSetConsole(fd);
    char release[128]={0},message[256];size_t n=sizeof(release);
    sysctlbyname("kern.osrelease",release,&n,NULL,0);
    n=(size_t)snprintf(message,sizeof(message),"\nBEER_GUEST_STARTED pid=%d Darwin=%s AppleObjCRuntime=1\n",getpid(),release);write(fd,message,n);
    id string=BeerString("BEER_GUEST_COREFOUNDATION_OK\n");
    if(!BeerCString(string,message,sizeof(message)))return 1;write(fd,message,strlen(message));
    id<MTLDevice> device=MTLCreateSystemDefaultDevice();
    MTLCompileOptions *options=[MTLCompileOptions new];options.languageVersion=MTLLanguageVersion1_2;options.fastMathEnabled=NO;
    id<MTLLibrary> library=[device newLibraryWithSource:BeerString(beer_shader_source) options:options error:NULL];
    if(!library){write(fd,"BEER_GUEST_FAIL library\n",24);return 1;}
    MTLRenderPipelineDescriptor *pipelineDesc=[MTLRenderPipelineDescriptor new];
    pipelineDesc.vertexFunction=[library newFunctionWithName:BeerString("triangleVertex")];
    pipelineDesc.fragmentFunction=[library newFunctionWithName:BeerString("triangleFragment")];
    [pipelineDesc.colorAttachments objectAtIndexedSubscript:0].pixelFormat=MTLPixelFormatRGBA8Unorm;
    id<MTLRenderPipelineState> pipeline=[device newRenderPipelineStateWithDescriptor:pipelineDesc error:NULL];
    id<MTLCommandQueue> queue=[device newCommandQueue];
    MTLTextureDescriptor *textureDesc=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:512 height:512 mipmapped:NO];
    textureDesc.usage=MTLTextureUsageRenderTarget;textureDesc.storageMode=MTLStorageModeShared;
    id<MTLTexture> texture=[device newTextureWithDescriptor:textureDesc];
    if(!pipeline || !queue || !texture){write(fd,"BEER_GUEST_FAIL setup\n",22);return 1;}
    for(unsigned frame=0;frame<3;frame++) {
        float angle=frame*1.57079632679f;
        MTLRenderPassDescriptor *pass=[MTLRenderPassDescriptor renderPassDescriptor];
        MTLRenderPassColorAttachmentDescriptor *color=[pass.colorAttachments objectAtIndexedSubscript:0];
        color.texture=texture;color.loadAction=MTLLoadActionClear;color.storeAction=MTLStoreActionStore;color.clearColor=MTLClearColorMake(0.025,0.03,0.04,1);
        id<MTLCommandBuffer> command=[queue commandBuffer];
        id<MTLRenderCommandEncoder> encoder=[command renderCommandEncoderWithDescriptor:pass];
        [encoder setRenderPipelineState:pipeline];[encoder setVertexBytes:&angle length:sizeof(angle) atIndex:0];
        [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];[encoder endEncoding];
        [command commit];[command waitUntilCompleted];
        if(command.status!=MTLCommandBufferStatusCompleted){write(fd,"BEER_GUEST_FAIL command\n",24);return 1;}
        n=(size_t)snprintf(message,sizeof(message),"BEER_GUEST_FRAME_COMPLETE frame=%u radians=%.9f HOST_GPU_ACKNOWLEDGED\n",frame,angle);write(fd,message,n);
        sleep(1);
    }
    const char *success="BEER_GUEST_METAL_PASS: 3 iOS guest submissions acknowledged by host Vulkan\n";
    write(fd,success,strlen(success));close(fd);return 0;
}
