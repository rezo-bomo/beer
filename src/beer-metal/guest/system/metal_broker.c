// Root-only console access for Metal callers, one bounded RPC per connection.
#include "broker_platform.h"
#define MAX_PACKET (1024u*1024u)
static int line(int fd,char *buffer,size_t capacity,uint64_t deadline,int bulk){
 size_t n=0;
 while(n+1<capacity){
  uint64_t now=beer_milliseconds();if(now>=deadline)return -1;
  struct pollfd p={fd,POLLIN,0};if(poll(&p,1,(int)(deadline-now))<=0)return -1;
  long count=read(fd,buffer+n,bulk?capacity-n-1:1);if(count<=0)return -1;
  size_t end=n+(size_t)count;
  for(;n<end;n++)if(buffer[n]=='\n'){buffer[++n]=0;return (int)n;}
 }return -1;
}
static int peer_uid(int fd,unsigned *uid){
#ifdef __APPLE__
 unsigned gid;return getpeereid(fd,uid,&gid);
#else
 struct ucred peer;socklen_t n=sizeof(peer);int r=getsockopt(fd,SOL_SOCKET,SO_PEERCRED,&peer,&n);if(!r)*uid=peer.uid;return r;
#endif
}
static void no_sigpipe(int fd){
 int one=1;
#ifdef __APPLE__
 setsockopt(fd,0xffff,0x1022,&one,sizeof(one)); // SO_NOSIGPIPE
#else
 (void)fd;(void)one;
#endif
}
int main(int argc,char **argv){
#ifndef __APPLE__
 signal(SIGPIPE,SIG_IGN);
#endif
 const char *path=BEER_BROKER_PATH,*console_path="/dev/console";unsigned allowed=501;
 // Explicit paths also permit a host pseudoterminal integration test.
 if(argc==4){path=argv[1];console_path=argv[2];allowed=(unsigned)strtoul(argv[3],0,10);}
 else if(argc!=1)return 2;
 int uart=open(console_path,2|0x20000);if(uart<0)return 3;
 int server=socket(AF_UNIX,SOCK_STREAM,0);if(server<0)return 4;no_sigpipe(server);
 struct sockaddr_un address;unsigned length=beer_socket_address(&address,path);if(!length)return 5;
 unlink(path);if(bind(server,(const struct sockaddr*)&address,length))return 6;
 if(chown(path,0,allowed)||chmod(path,0660)){
#ifdef __APPLE__
  return 7;
#endif
 }
 if(listen(server,8))return 8;
 char *packet=malloc(MAX_PACKET);if(!packet)return 9;
 uint64_t serial=beer_milliseconds()<<20;
 const char ready[]="BEER_BROKER READY\n";beer_write_all(uart,ready,sizeof(ready)-1);
 for(;;){
  int client=accept(server,0,0);if(client<0)continue;no_sigpipe(client);
  unsigned uid=~0u;
  if(peer_uid(client,&uid)||(uid!=0&&uid!=allowed)){close(client);continue;}
  int n=line(client,packet,MAX_PACKET,beer_milliseconds()+30000,1);
  if(n>0&&n>12&&memcmp(packet,"BEER_SUBMIT:",12)==0){
   unsigned long long token=(unsigned long long)++serial;
   char identity[160],expected[100],retry[100];int k=snprintf(identity,sizeof(identity),"BEER_BROKER CLIENT uid=%u token=%llu\n",uid,token);beer_write_all(uart,identity,(size_t)k);
   int prefix=snprintf(expected,sizeof(expected),"BEER_BROKER_REPLY:%llu:",token);
   int retry_length=snprintf(retry,sizeof(retry),"BEER_BROKER_RETRY:%llu",token);unsigned retransmissions=0;
   if(!beer_write_all(uart,packet,(size_t)n)){
    char reply[4096];
    uint64_t deadline=beer_milliseconds()+30000;
    // Ignore UART console noise; forward only the completion/error reply.
    for(int attempts=0;attempts<128;attempts++){
     int r=line(uart,reply,sizeof(reply),deadline,0);if(r<0)break;
     if(r>=retry_length&&!memcmp(reply,retry,(size_t)retry_length)&&(reply[retry_length]=='\n'||reply[retry_length]=='\r')){
      if(++retransmissions>3||beer_write_all(uart,packet,(size_t)n))break;
      continue;
     }
     if(r>prefix+11&&!memcmp(reply,expected,(size_t)prefix)&&!memcmp(reply+prefix,"BEER_REPLY:",11)){
      beer_write_all(client,reply+prefix,(size_t)(r-prefix));break;
     }
    }
   }
  }
  close(client);
 }
}
