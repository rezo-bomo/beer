#pragma once
#ifndef __APPLE__
#define _GNU_SOURCE 1
#endif
#include <stddef.h>
#include <stdint.h>
#ifdef __APPLE__
// Darwin socket ABI declarations, kept separate from Linux's sockaddr layout.
struct sockaddr { unsigned char len,family;char data[14]; };
struct sockaddr_un { unsigned char sun_len,sun_family;char sun_path[104]; };
struct pollfd { int fd;short events,revents; };
#define AF_UNIX 1
#define SOCK_STREAM 1
#define POLLIN 1
extern int socket(int,int,int),connect(int,const struct sockaddr*,unsigned);
extern int bind(int,const struct sockaddr*,unsigned),listen(int,int),accept(int,struct sockaddr*,unsigned*);
extern int getpeereid(int,unsigned*,unsigned*),poll(struct pollfd*,unsigned,int);
extern int setsockopt(int,int,int,const void*,unsigned),unlink(const char*),chown(const char*,unsigned,unsigned),chmod(const char*,unsigned short);
extern int open(const char*,int,...),close(int),snprintf(char*,size_t,const char*,...);
extern long read(int,void*,size_t),write(int,const void*,size_t);
extern size_t strlen(const char*);extern void *memset(void*,int,size_t),*memcpy(void*,const void*,size_t);
extern int memcmp(const void*,const void*,size_t);
struct timespec { long tv_sec,tv_nsec; };
extern int clock_gettime(int,struct timespec*);
#define CLOCK_MONOTONIC 6
extern void *malloc(size_t);extern void free(void*);extern int strcmp(const char*,const char*);
extern unsigned long strtoul(const char*,char**,int);
#else
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/stat.h>
#include <poll.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#include <time.h>
#endif
#define BEER_BROKER_PATH "/private/var/run/beer-metal.sock"
static inline uint64_t beer_milliseconds(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return (uint64_t)t.tv_sec*1000+(uint64_t)t.tv_nsec/1000000;}
static inline unsigned beer_socket_address(struct sockaddr_un *address,const char *path){
 size_t n=strlen(path);if(n>=sizeof(address->sun_path))return 0;
 memset(address,0,sizeof(*address));address->sun_family=AF_UNIX;memcpy(address->sun_path,path,n+1);
#ifdef __APPLE__
 address->sun_len=(unsigned char)(offsetof(struct sockaddr_un,sun_path)+n+1);
#endif
 return (unsigned)(offsetof(struct sockaddr_un,sun_path)+n+1);
}
static inline int beer_write_all(int fd,const char *bytes,size_t length){
 while(length){long n=write(fd,bytes,length);if(n<=0)return -1;bytes+=n;length-=(size_t)n;}return 0;
}
