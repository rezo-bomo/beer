#pragma once
#include <stddef.h>
#include <stdint.h>
typedef long ssize_t;
extern ssize_t write(int,const void *,size_t);
extern ssize_t read(int,void *,size_t);
extern int open(const char *,int,...);
extern int close(int);
extern unsigned sleep(unsigned);
extern int usleep(unsigned);
extern void *malloc(size_t);
extern void free(void *);
extern void *memcpy(void *,const void *,size_t);
extern void *memset(void *,int,size_t);
extern size_t strlen(const char *);
extern int strcmp(const char *,const char *);
extern char *strstr(const char *,const char *);
extern int snprintf(char *,size_t,const char *,...);
extern int printf(const char *,...);
extern int puts(const char *);
extern void exit(int);
extern int getpid(void);
extern int sysctlbyname(const char *,void *,size_t *,const void *,size_t);
extern int tcgetattr(int,void *);
extern int tcsetattr(int,int,const void *);
extern void cfmakeraw(void *);
extern void *CFStringCreateWithCString(void *,const char *,uint32_t);
extern _Bool CFStringGetCString(const void *,char *,long,uint32_t);
extern void CFRelease(const void *);
static inline id BeerString(const char *text) { return (id)CFStringCreateWithCString(NULL,text,0x08000100); }
static inline int BeerCString(id text,char *buffer,size_t size) { return CFStringGetCString((const void*)text,buffer,(long)size,0x08000100); }
void BeerGuestSetConsole(int fd);
