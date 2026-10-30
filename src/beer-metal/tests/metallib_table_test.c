// Sanitized host test of the same metadata parser compiled into both guest slices.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include "../guest/system/metallib_table.h"
int main(int argc,char **argv){
 assert(argc==2);FILE *f=fopen(argv[1],"rb");assert(f);assert(!fseek(f,0,SEEK_END));long size=ftell(f);assert(size>88&&size<BEER_METALLIB_LIMIT);rewind(f);
 unsigned char *data=malloc((size_t)size);assert(data&&fread(data,1,(size_t)size,f)==(size_t)size);fclose(f);
 struct BeerMetallibEntry *entries=malloc(sizeof(*entries)*BEER_METALLIB_ENTRIES);assert(entries);unsigned count=0;
 assert(beer_metallib_table(data,(size_t)size,entries,&count));assert(count>0);
 for(unsigned i=0;i<count;i++)assert(entries[i].offset<(uint64_t)size&&entries[i].length<=(uint64_t)size-entries[i].offset);
 unsigned valid=count;
 for(size_t n=0;n<88;n++)assert(!beer_metallib_table(data,n,entries,&count));
 assert(!beer_metallib_table(data,(size_t)size-1,entries,&count));
 uint32_t random=0x612e43;
 for(unsigned i=0;i<12000;i++){
  random=random*1664525u+1013904223u;size_t at=random%(size_t)size;unsigned char old=data[at];
  random=random*1664525u+1013904223u;data[at]^=(unsigned char)(random>>24);
  (void)beer_metallib_table(data,(size_t)size,entries,&count);data[at]=old;
 }
 for(size_t at=16;at<88;at++){
  unsigned char old=data[at];data[at]=255;(void)beer_metallib_table(data,(size_t)size,entries,&count);data[at]=old;
 }
 assert(beer_metallib_table(data,(size_t)size,entries,&count)&&count==valid);
 printf("PASS metallib metadata: %u functions, truncations, 12000 mutations, header bounds\n",valid);free(entries);free(data);return 0;
}
