// Metadata for the same vertex/fragment declaration subset as Beer's compiler.
#pragma once
#include <stddef.h>
static inline int beer_ident_char(char c) {
    return (c>='a'&&c<='z')||(c>='A'&&c<='Z')||c=='_'||(c>='0'&&c<='9');
}
static inline const char *beer_skip_space(const char *p) {
    for (;;) {
        while (*p==' '||*p=='\t'||*p=='\n'||*p=='\r')p++;
        if(p[0]=='/'&&p[1]=='/'){while(*p&&*p!='\n')p++;continue;}
        if(p[0]=='/'&&p[1]=='*'){p+=2;while(*p&&!(p[0]=='*'&&p[1]=='/'))p++;if(*p)p+=2;continue;}
        return p;
    }
}
static inline int beer_token_equal(const char *a,const char *b) {
    while(*a&&*a==*b){a++;b++;}return *a==*b;
}
static inline const char *beer_read_ident(const char *p,char token[128]) {
    p=beer_skip_space(p);size_t n=0;
    if(!beer_ident_char(*p)||(*p>='0'&&*p<='9'))return NULL;
    while(beer_ident_char(*p)){if(n+1>=128)return NULL;token[n++]=*p++;}
    token[n]=0;return p;
}
static inline unsigned BeerMSLFunctionType(const char *source,const char *name) {
    const char *p=source;unsigned depth=0,found=0;
    while(*(p=beer_skip_space(p))){
        if(*p=='{'){depth++;p++;continue;}
        if(*p=='}'){if(!depth)return 0;depth--;p++;continue;}
        char stage[128];const char *next=beer_read_ident(p,stage);
        if(!next){p++;continue;}
        p=next;if(depth)continue;
        unsigned kind=beer_token_equal(stage,"vertex")?1:beer_token_equal(stage,"fragment")?2:0;
        if(!kind)continue;
        char result[128],entry[128];const char *q=beer_read_ident(p,result);
        if(!q||(q=beer_read_ident(q,entry))==NULL)continue;
        q=beer_skip_space(q);
        if(*q=='('&&beer_token_equal(entry,name)){if(found)return 0;found=kind;}
    }
    return depth?0:found;
}
