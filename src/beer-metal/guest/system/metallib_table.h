// Original Beer container inspection. This indexes metadata, not shader execution.
// Hash verification and AIR validation are mandatory in the host compiler before use.
#pragma once
#include <stddef.h>
#include <stdint.h>

#define BEER_METALLIB_LIMIT (8u*1024u*1024u)
#define BEER_METALLIB_ENTRIES 1024u
struct BeerMetallibEntry {char name[128];unsigned type;uint64_t offset,length;unsigned char hash[32];};
static uint64_t beer_le(const unsigned char *p,unsigned n){uint64_t v=0;for(unsigned i=0;i<n;i++)v|=(uint64_t)p[i]<<(8*i);return v;}
static int beer_tag(const unsigned char *p,const char *s){return p[0]==s[0]&&p[1]==s[1]&&p[2]==s[2]&&p[3]==s[3];}
static int beer_metallib_table(const unsigned char *p,size_t n,struct BeerMetallibEntry *entries,unsigned *total){
 if(n<88||n>BEER_METALLIB_LIMIT||!beer_tag(p,"MTLB")||beer_le(p+6,2)<1||beer_le(p+6,2)>2||p[10])return 0;
 uint64_t size=beer_le(p+16,8);if(size!=n)return 0;
 uint64_t base[4],length[4];for(unsigned i=0;i<4;i++){base[i]=beer_le(p+24+16*i,8);length[i]=beer_le(p+32+16*i,8);if(base[i]<88||base[i]>size||length[i]>size-base[i])return 0;}
 uint64_t at=base[0];if(size-at<4||length[0]>size-at-4)return 0;
 unsigned count=(unsigned)beer_le(p+at,4);if(count>BEER_METALLIB_ENTRIES||count*8u>length[0])return 0;
 at+=4;uint64_t end=at+length[0];
 for(unsigned i=0;i<count;i++){
  if(end-at<8)return 0;
  uint64_t record=beer_le(p+at,4);if(record<8||record>end-at)return 0;
  uint64_t stop=at+record;at+=4;unsigned have=0,seen=0;uint32_t tags[32];int terminated=0;
  struct BeerMetallibEntry *e=entries+i;e->name[0]=0;
  while(stop-at>=4){
   if(beer_tag(p+at,"ENDT")){if(stop-at!=4)return 0;at+=4;terminated=1;break;}
   if(stop-at<6||seen==32)return 0;
   uint32_t key=(uint32_t)beer_le(p+at,4);for(unsigned j=0;j<seen;j++)if(tags[j]==key)return 0;tags[seen++]=key;
   const unsigned char *tag=p+at;uint64_t len=beer_le(p+at+4,2);at+=6;if(len>stop-at)return 0;
   if(beer_tag(tag,"NAME")){
    if(len<2||len>sizeof(e->name)||p[at+len-1])return 0;
    for(unsigned j=0;j<len-1;j++){unsigned char c=p[at+j];if(c<32||c>126)return 0;e->name[j]=(char)c;}e->name[len-1]=0;have|=1;
   }else if(beer_tag(tag,"TYPE")){if(len!=1||p[at]>2)return 0;e->type=p[at];have|=2;
   }else if(beer_tag(tag,"HASH")){if(len!=32)return 0;for(unsigned j=0;j<32;j++)e->hash[j]=p[at+j];have|=4;
   }else if(beer_tag(tag,"MDSZ")){if(len!=8)return 0;e->length=beer_le(p+at,8);have|=8;
   }else if(beer_tag(tag,"OFFT")){if(len!=24)return 0;e->offset=beer_le(p+at+16,8);have|=16;}
   at+=len;
  }
  if(!terminated||at!=stop||have!=31||e->offset>length[3]||e->length>length[3]-e->offset)return 0;
  e->offset+=base[3];
  for(unsigned j=0;j<i;j++){unsigned k=0;while(entries[j].name[k]&&entries[j].name[k]==e->name[k])k++;if(entries[j].name[k]==e->name[k])return 0;}
 }
 if(at!=end)return 0;
 *total=count;return 1;
}
