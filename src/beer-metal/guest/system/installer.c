// Runs only in the separate research restore ramdisk on disposable test disks.
#include <stddef.h>
#include <stdint.h>
#include "provider_bytes.h"
extern int open(const char*,int,...),close(int),mkdir(const char*,unsigned short),fsync(int),unmount(const char*,int),chmod(const char*,unsigned short);
extern long read(int,void*,size_t),write(int,const void*,size_t);
extern int snprintf(char*,size_t,const char*,...),posix_spawn(int*,const char*,const void*,const void*,char*const[],char*const[]),waitpid(int,int*,int),*__error(void);
extern unsigned sleep(unsigned);extern void sync(void);
struct dirent { uint64_t ino,seek;uint16_t reclen,namlen;uint8_t type;char name[1024]; };
extern void *opendir(const char*);extern struct dirent *readdir(void*);extern int closedir(void*);
static int console=1;
static void logline(const char*step,int value){char b[256];int n=snprintf(b,sizeof(b),"BEER_INSTALL %s value=%d errno=%d\n",step,value,*__error());write(console,b,(size_t)n);}
static int install_file(const char*path,const unsigned char*bytes,size_t length,unsigned short mode){
 // A new path avoids all compressed file mutation and preserves Apple's libraries.

 int fd=open(path,2|0x200|0x400,mode);if(fd<0){logline("OPEN_FAILED",fd);return 4;}
 size_t at=0;while(at<length){long n=write(fd,bytes+at,length-at);if(n<=0){logline("WRITE_FAILED",(int)n);close(fd);return 5;}at+=(size_t)n;}
 int r=fsync(fd);close(fd);if(r){logline("FSYNC_FAILED",r);return 6;}chmod(path,mode);
 fd=open(path,0);if(fd<0)return 7;unsigned char b[4096];at=0;
 while(at<length){size_t want=length-at;if(want>sizeof(b))want=sizeof(b);long n=read(fd,b,want);if(n<=0)return 8;for(long i=0;i<n;i++)if(b[i]!=bytes[at+(size_t)i]){logline("VERIFY_FAILED",(int)at);return 9;}at+=(size_t)n;}
 close(fd);return 0;
}
int main(void){
 console=open("/dev/console",2|0x20000);if(console<0)console=1;
 logline("START",0);mkdir("/mnt1",0755);
 sleep(3);void *dir=opendir("/dev");if(dir){struct dirent *ent;while((ent=readdir(dir))){if(ent->name[0]=='d' && ent->name[1]=='i' && ent->name[2]=='s' && ent->name[3]=='k'){char b[256];int n=snprintf(b,sizeof(b),"BEER_INSTALL DEVICE %s\n",ent->name);write(console,b,(size_t)n);}}closedir(dir);}

 int fd=-1;for(int i=0;i<60;i++){fd=open("/dev/disk0s1s1",0);if(fd>=0)break;sleep(1);}if(fd<0){logline("NO_SYSTEM_DEVICE",fd);return 1;}close(fd);
 char*args[]={"/sbin/mount_apfs","-o","rw","/dev/disk0s1s1","/mnt1",0};char*env[]={"PATH=/sbin:/bin:/usr/bin",0};int pid=0,status=0;
 int r=posix_spawn(&pid,args[0],0,0,args,env);logline("SPAWN_MOUNT",r);if(r)return 2;
 if(waitpid(pid,&status,0)!=pid||status){logline("MOUNT_FAILED",status);return 3;}
 int r1=install_file("/mnt1/usr/lib/libBeerSystem.dylib",provider_bytes,sizeof(provider_bytes),0755);
 int r2=r1?0:install_file("/mnt1/usr/bin/beer-system-probe",probe_bytes,sizeof(probe_bytes),0755);
 int r3=(r1||r2)?0:install_file("/mnt1/System/Library/LaunchDaemons/dev.beer.system-probe.plist",daemon_bytes,sizeof(daemon_bytes),0644);
 int r4=(r1||r2||r3)?0:install_file("/mnt1/System/Library/xpc/launchd.plist",launchd_cache_bytes,sizeof(launchd_cache_bytes),0644);
 int r5=(r1||r2||r3||r4)?0:install_file("/mnt1/usr/libexec/beer-metal-broker",broker_bytes,sizeof(broker_bytes),0755);
 int r6=(r1||r2||r3||r4||r5)?0:install_file("/mnt1/usr/share/beer-rotating.metallib",owned_air_bytes,sizeof(owned_air_bytes),0644);
 int r7=(r1||r2||r3||r4||r5||r6)?0:install_file("/mnt1/usr/share/beer-half.metallib",owned_half_bytes,sizeof(owned_half_bytes),0644);
 if(r1||r2||r3||r4||r5||r6||r7){logline("INSTALL_FAILED",r1+r2+r3+r4+r5+r6+r7);unmount("/mnt1",0);return 11;}
 size_t at=sizeof(provider_bytes)+sizeof(probe_bytes)+sizeof(broker_bytes)+sizeof(owned_air_bytes)+sizeof(owned_half_bytes)+sizeof(daemon_bytes)+sizeof(launchd_cache_bytes);
 sync();r=unmount("/mnt1",0);logline("UNMOUNT",r);if(r)return 10;
 logline("PASS",(int)at);return 0;
}
