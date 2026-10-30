// Experimental provider for Apple's system Metal entry point.
// This reuses the real source-API subset. Unsupported selectors remain errors.
#include <stddef.h>
#define BEER_SYSTEM_METAL 1
#define MTLCreateSystemDefaultDevice BeerCreatePrototypeDevice
static int BeerSystemOpenCommandTransport(void);
#define BEER_OPEN_COMMAND_TRANSPORT BeerSystemOpenCommandTransport
static id BeerSystemCommandError(void);
#define BEER_COMMAND_ERROR BeerSystemCommandError
static int BeerSystemPipelinePreflight(id,id *);
#define BEER_SYSTEM_PIPELINE_PREFLIGHT(d,e) BeerSystemPipelinePreflight((id)(d),(id *)(e))
static id BeerSystemPipelineLibrary(id);
#define BEER_PIPELINE_LIBRARY(d) BeerSystemPipelineLibrary((id)(d))
static int BeerSystemEncodeDraw(id,id,void *,float,unsigned,unsigned,unsigned,char *,unsigned long);
#define BEER_ENCODE_COMPILED_DRAW BeerSystemEncodeDraw
static void BeerSystemTrace(const char *);
#define BEER_SYSTEM_TRACE BeerSystemTrace
#include "../guest_metal.m"
#include "broker_platform.h"
#include "metallib_table.h"
@protocol BeerStencilDescriptor
- (NSUInteger)stencilCompareFunction;
- (NSUInteger)stencilFailureOperation;
- (NSUInteger)depthFailureOperation;
- (NSUInteger)depthStencilPassOperation;
@end
@protocol BeerDepthDescriptor
- (NSUInteger)depthCompareFunction;
- (BOOL)isDepthWriteEnabled;
- (id<BeerStencilDescriptor>)frontFaceStencil;
- (id<BeerStencilDescriptor>)backFaceStencil;
- (NSString *)label;
@end
@interface BGDepthStencil : NSObject { @public BGDevice *owner;NSString *_label; }
@end
@implementation BGDepthStencil
- (id)device{return owner;}
- (NSString *)label{return _label;}
- (void)dealloc{[owner release];[_label release];[super dealloc];}
@end
static BOOL inactive_stencil(id<BeerStencilDescriptor> descriptor){
 // Always + Keep for all outcomes cannot change coverage or stencil values.
 return !descriptor || ([descriptor stencilCompareFunction]==7 &&
  [descriptor stencilFailureOperation]==0 && [descriptor depthFailureOperation]==0 &&
  [descriptor depthStencilPassOperation]==0);
}
extern const char *sel_getName(SEL);
extern const char *getprogname(void);
extern void *CFErrorCreate(void *,const void *,long,const void *);
static id BeerSystemCommandError(void){
 id domain=BeerString("BeerMetalTranslationError");id error=[(id)CFErrorCreate(NULL,domain,2,NULL) autorelease];[domain release];return error;
}
static void system_diagnostic_file(const char *line,size_t length){
 char path[160];snprintf(path,sizeof(path),"/private/var/tmp/beer-metal-%d.log",getpid());
 int fd=open(path,1|0x200|8,0600);
 if(fd>=0){write(fd,line,length);close(fd);}
}
static void system_log(const char *line){size_t length=strlen(line);write(console,line,length);system_diagnostic_file(line,length);}
static void BeerSystemTrace(const char *call){
 // Keep ordinary draw/queue methods free of diagnostic filesystem writes.
 // Explicit pipeline/library events and refusals retain their own diagnostics.
 if(strstr(call,"refused")||strstr(call,"UNIMPLEMENTED")||strstr(call,"maxFragment")){
  char line[512];snprintf(line,sizeof(line),"BEER_GUEST_METAL_CALL %s\n",call);system_log(line);
 }
}
@interface NSObject (BeerInspect)
- (BOOL)respondsToSelector:(SEL)selector;
- (NSString *)description;
@end
@protocol BeerArray
- (NSUInteger)count;
- (id)objectAtIndex:(NSUInteger)index;
@end
extern void *CFArrayCreateMutable(void *,long,const void *);
extern void CFArrayAppendValue(void *,const void *);
extern const unsigned char kCFTypeArrayCallBacks[];
@protocol BeerConstantValues
- (id)newIndexedConstantArray;
- (id)newNamedConstantArray;
@end
@protocol BeerConstantValue
- (NSUInteger)index;
- (NSUInteger)dataType;
- (NSString *)name;
- (const void *)data;
@end
@interface BGCompiledLibrary : BGLibrary { @public
 unsigned char *bytes;size_t length;struct BeerMetallibEntry *entries;unsigned count;uint32_t crc;
 BGDevice *owner;NSString *_label;id names;
}
@end
@interface BGCompiledFunction : BGFunction { @public BGCompiledLibrary *owner;id constants;char constantsJSON[8192]; }
@end
@implementation BGCompiledFunction
- (id)device{return owner->owner;}
- (void)dealloc{[owner release];[constants release];[super dealloc];}
@end
@implementation BGCompiledLibrary
- (id)device{return owner;}
- (id)functionNames{return names;}
- (NSString *)label{return _label;}
- (void)setLabel:(NSString *)value{NSString *copy=[value copy];[_label release];_label=copy;}
- (void)dealloc{free(bytes);free(entries);[owner release];[_label release];[names release];[super dealloc];}
- (id)newFunctionWithName:(NSString *)name{
 char text[128];if(!BeerCString(name,text,sizeof(text)))return nil;
 for(unsigned i=0;i<count;i++)if(!strcmp(text,entries[i].name)){
  BGCompiledFunction *function=[BGCompiledFunction new];function->_name=[name copy];function->kind=entries[i].type+1;function->compiled=YES;function->owner=[self retain];memcpy(function->entry,text,strlen(text)+1);
  memcpy(function->constantsJSON,"{}",3);
  char line[256];snprintf(line,sizeof(line),"BEER_SYSTEM_LIBRARY_FUNCTION name=%s type=%lu metadata_only=1\n",text,(unsigned long)function->kind);system_log(line);return function;
 }
 return nil;
}
- (id)newFunctionWithName:(NSString *)name constantValues:(id<BeerConstantValues>)values error:(NSError **)error{
 if(error)*error=nil;
 BGCompiledFunction *function=[self newFunctionWithName:name];if(!function){if(error)*error=BeerSystemCommandError();return nil;}
 function->constants=[(id)values copy];
 values=(id<BeerConstantValues>)function->constants;
 size_t used=1;function->constantsJSON[0]='{';unsigned serialized=0;
 // Read actual values through the pinned system object's own accessors. No ivar
 // layout or pointer-authentication assumptions, and no guessed specialization.
 if(values){
  if(![(id)values respondsToSelector:@selector(newIndexedConstantArray)]||![(id)values respondsToSelector:@selector(newNamedConstantArray)]){
   system_log("BEER_SYSTEM_CONSTANTS refused unknown values representation\n");[function release];if(error)*error=BeerSystemCommandError();return nil;
  }
  id<BeerArray> arrays[2]={[values newIndexedConstantArray],[values newNamedConstantArray]};
  for(unsigned named=0;named<2;named++){
   NSUInteger n=[arrays[named] count];if(n>256){[(id)arrays[0] release];[(id)arrays[1] release];[function release];if(error)*error=BeerSystemCommandError();return nil;}
   for(NSUInteger i=0;i<n;i++){
    id<BeerConstantValue> value=[arrays[named] objectAtIndex:i];
    char detail[2048]={0};BeerCString([(id)value description],detail,sizeof(detail));
    char line[2400];snprintf(line,sizeof(line),"BEER_SYSTEM_FUNCTION_CONSTANT function=%s named=%u type=%lu detail=%s\n",function->entry,named,(unsigned long)[value dataType],detail);system_log(line);
    const char *kind=NULL;unsigned size=0;int sign=0;
    // Scalar MTLDataType ABI values. Other representations are refused before
    // compilation; their bytes must not be guessed from a description string.
    switch([value dataType]){case 53:kind="bool";size=1;break;case 49:kind="uchar";size=1;break;case 41:kind="ushort";size=2;break;case 33:kind="uint";size=4;break;case 29:kind="int";size=4;sign=1;break;}
    char key[264]={0};BOOL valid=kind&&[value data];
    if(named){
     memcpy(key,"name:",5);if(!BeerCString([value name],key+5,sizeof(key)-5)||!key[5])valid=NO;
     for(unsigned j=5;key[j];j++)if(!((key[j]>='a'&&key[j]<='z')||(key[j]>='A'&&key[j]<='Z')||(key[j]>='0'&&key[j]<='9')||key[j]=='_'||key[j]=='.'||key[j]=='$'))valid=NO;
    }else{if([value index]>65535)valid=NO;snprintf(key,sizeof(key),"%lu",(unsigned long)[value index]);}
    if(!valid){char rejected[512];snprintf(rejected,sizeof(rejected),"BEER_SYSTEM_CONSTANTS refused binding=%s type=%lu\n",key,(unsigned long)[value dataType]);system_log(rejected);[(id)arrays[0] release];[(id)arrays[1] release];[function release];if(error)*error=BeerSystemCommandError();return nil;}
    uint32_t number=0;memcpy(&number,[value data],size);long numeric=sign?(long)(int32_t)number:(long)number;
    char captured[768];snprintf(captured,sizeof(captured),"BEER_SYSTEM_CONSTANT_VALUE function=%s binding=%s type=%s value=%ld\n",function->entry,key,kind,numeric);system_log(captured);
    int written=snprintf(function->constantsJSON+used,sizeof(function->constantsJSON)-used,"%s\"%s\":{\"type\":\"%s\",\"value\":%ld}",serialized?",":"",key,kind,numeric);
    if(written<0||(size_t)written>=sizeof(function->constantsJSON)-used-2){[(id)arrays[0] release];[(id)arrays[1] release];[function release];if(error)*error=BeerSystemCommandError();return nil;}
    used+=(size_t)written;serialized++;
   }
  }
  [(id)arrays[0] release];[(id)arrays[1] release];
 }
 function->constantsJSON[used++]='}';function->constantsJSON[used]=0;
 return function;
}
- (id)newFunctionWithName:(NSString *)name constantValues:(id)values pipelineLibrary:(id)cache error:(NSError **)error{
 if(cache){if(error)*error=BeerSystemCommandError();return nil;}
 return [self newFunctionWithName:name constantValues:values error:error];
}
@end
@protocol BeerPipelineContract
- (NSUInteger)sampleCount;
- (NSUInteger)depthAttachmentPixelFormat;
- (NSUInteger)stencilAttachmentPixelFormat;
- (id)vertexDescriptor;
- (BOOL)isBlendingEnabled;
- (BOOL)isAlphaToCoverageEnabled;
- (BOOL)isAlphaToOneEnabled;
- (BOOL)isRasterizationEnabled;
- (id)attributes;
- (NSUInteger)format;
@end
static int compiled_identity(BGCompiledFunction *vertex,BGCompiledFunction *fragment,char *body,size_t capacity,unsigned serial,const char *op){
 if(!vertex||!fragment||!vertex->compiled||!fragment->compiled||vertex->owner!=fragment->owner||vertex->kind!=1||fragment->kind!=2)return -1;
 BGCompiledLibrary *lib=vertex->owner;
 const char *process=getprogname();if(!process||strlen(process)>128)return -1;
 for(unsigned i=0;process[i];i++)if(!((process[i]>='a'&&process[i]<='z')||(process[i]>='A'&&process[i]<='Z')||(process[i]>='0'&&process[i]<='9')||process[i]=='_'||process[i]=='.'||process[i]=='-'))return -1;
 for(unsigned stage=0;stage<2;stage++){const char *name=stage?fragment->entry:vertex->entry;for(unsigned i=0;name[i];i++)if(!((name[i]>='a'&&name[i]<='z')||(name[i]>='A'&&name[i]<='Z')||(name[i]>='0'&&name[i]<='9')||name[i]=='_'||name[i]=='.'||name[i]=='$'))return -1;}
 return snprintf(body,capacity,"{\"protocol\":2,\"op\":\"%s\",\"id\":%u,\"guest_pid\":%d,\"guest_process\":\"%s\",\"library_crc32\":%u,\"library_length\":%lu,\"vertex\":\"%s\",\"fragment\":\"%s\",\"constants\":{\"vertex\":%s,\"fragment\":%s}",op,serial,getpid(),process,lib->crc,(unsigned long)lib->length,vertex->entry,fragment->entry,vertex->constantsJSON,fragment->constantsJSON);
}
static id BeerSystemPipelineLibrary(id descriptor){
 BGFunction *vertex=[descriptor vertexFunction];return vertex&&vertex->compiled?((BGCompiledFunction *)vertex)->owner:lastLibrary;
}
static int BeerSystemEncodeDraw(id p,id t,void *color,float angle,unsigned first,unsigned count,unsigned serial,char *body,unsigned long capacity){
 BGPipeline *pipeline=p;BGTexture *texture=t;MTLClearColor *clear=color;
 int n=compiled_identity((BGCompiledFunction *)pipeline->vertex,(BGCompiledFunction *)pipeline->fragment,body,capacity,serial,"draw");
 if(n<0||(unsigned long)n>=capacity)return -1;
 int m=snprintf(body+n,capacity-(unsigned long)n,",\"width\":%lu,\"height\":%lu,\"clear\":[%.9f,%.9f,%.9f,%.9f],\"angle\":%.9f,\"first\":%u,\"count\":%u}",(unsigned long)texture->width,(unsigned long)texture->height,clear->red,clear->green,clear->blue,clear->alpha,angle,first,count);
 return m<0?-1:n+m;
}
static int BeerSystemPipelinePreflight(id descriptor,id *error){
 BGFunction *vertex=[descriptor vertexFunction],*fragment=[descriptor fragmentFunction];
 if((vertex&&vertex->compiled)||(fragment&&fragment->compiled)){
  char line[512];snprintf(line,sizeof(line),"BEER_SYSTEM_COMPILED_PIPELINE requested vertex=%s fragment=%s\n",vertex?vertex->entry:"nil",fragment?fragment->entry:"nil");system_log(line);
  id<BeerPipelineContract> details=descriptor;BOOL supported=[details sampleCount]==1&&![details depthAttachmentPixelFormat]&&![details stencilAttachmentPixelFormat]&&![details isAlphaToCoverageEnabled]&&![details isAlphaToOneEnabled]&&[details isRasterizationEnabled];
  char contract[512];snprintf(contract,sizeof(contract),"BEER_SYSTEM_PIPELINE_CONTRACT samples=%lu depth=%lu stencil=%lu vertex_descriptor=%p alpha_coverage=%u alpha_one=%u raster=%u\n",(unsigned long)[details sampleCount],(unsigned long)[details depthAttachmentPixelFormat],(unsigned long)[details stencilAttachmentPixelFormat],[details vertexDescriptor],[details isAlphaToCoverageEnabled],[details isAlphaToOneEnabled],[details isRasterizationEnabled]);system_log(contract);
  id<BeerPipelineContract> vd=[details vertexDescriptor];if(vd){id attrs=[vd attributes];for(unsigned i=0;i<31;i++)if([(id<BeerPipelineContract>)[attrs objectAtIndexedSubscript:i] format])supported=NO;}
  for(unsigned i=0;i<8;i++){id attachment=[[descriptor colorAttachments] objectAtIndexedSubscript:i];NSUInteger format=[attachment pixelFormat];BOOL blend=[(id<BeerPipelineContract>)attachment isBlendingEnabled];snprintf(contract,sizeof(contract),"BEER_SYSTEM_PIPELINE_COLOR index=%u format=%lu blend=%u\n",i,(unsigned long)format,blend);system_log(contract);if(format!=(i?0:MTLPixelFormatRGBA8Unorm)||blend)supported=NO;}
  if(!supported){system_log("BEER_SYSTEM_COMPILED_PIPELINE refused unsupported descriptor contract\n");if(error)*error=BeerSystemCommandError();return 0;}
  static unsigned serial=0;unsigned token=++serial;char body[16000],packet[16400];int n=compiled_identity((BGCompiledFunction *)vertex,(BGCompiledFunction *)fragment,body,sizeof(body),token,"compile");
  if(n<0||(size_t)n+2>=sizeof(body)){if(error)*error=BeerSystemCommandError();return 0;}
  body[n++]='}';body[n]=0;int length=snprintf(packet,sizeof(packet),"\nBEER_SUBMIT:%d:%08x:%s\n",n,crc32_bytes((const unsigned char *)body,(size_t)n),body);
  int complete=submit_and_wait(packet,(size_t)length,token);
  system_log(complete?"BEER_SYSTEM_COMPILED_PIPELINE HOST_VULKAN_PREPARED\n":"BEER_SYSTEM_COMPILED_PIPELINE refused host translation or pipeline creation\n");
  if(!complete&&error)*error=BeerSystemCommandError();return complete;
 }
 return 1;
}
@implementation BGDevice (SystemDepthState)
- (NSUInteger)maxTextureWidth2D{return 4096;}
- (NSUInteger)maxTextureHeight2D{return 4096;}
- (NSUInteger)maxFragmentTextures{trace("maxFragmentTextures=0; sampled-resource binding not implemented");return 0;}
- (NSUInteger)maxFragmentSamplers{trace("maxFragmentSamplers=0; sampler binding not implemented");return 0;}
- (NSUInteger)maxColorAttachments{return 1;}
- (BOOL)supportsYCBCRFormats12{return NO;}
- (NSUInteger)iosurfaceReadOnlyTextureAlignmentBytes{
 // Resource uploads will use 256-byte rows; this does not advertise IOSurface
 // texture construction. That method must still refuse until its path exists.
 return 256;
}
- (id)newPipelineLibraryWithFilePath:(NSString *)path error:(NSError **)error{
 char text[768]={0};if(path)BeerCString(path,text,sizeof(text));
 char line[896];snprintf(line,sizeof(line),"BEER_SYSTEM_PIPELINE_LIBRARY unavailable file=%s\n",text);system_log(line);
 if(error)*error=BeerSystemCommandError();return nil;
}
- (BOOL)supportsMemorylessRenderTargets{return NO;}
- (NSUInteger)minConstantBufferAlignmentBytes{
 // Beer reserves 256-byte constant slots. Intel's measured Vulkan requirement
 // is 64 bytes, so every slot meets the underlying alignment requirement.
 return 256;
}
- (id)newLibraryWithFile:(NSString *)path error:(NSError **)error{
 if(error)*error=nil;
 char text[768]={0};if(!path||!BeerCString(path,text,sizeof(text)))goto refused;
 int fd=open(text,0);if(fd<0)goto refused;
 unsigned char header[88];size_t at=0;while(at<sizeof(header)){ssize_t n=read(fd,header+at,sizeof(header)-at);if(n<=0){close(fd);goto refused;}at+=(size_t)n;}
 size_t size=(size_t)beer_le(header+16,8);if(size<88||size>BEER_METALLIB_LIMIT){close(fd);goto refused;}
 BGCompiledLibrary *result=[BGCompiledLibrary new];result->bytes=malloc(size);result->entries=malloc(sizeof(*result->entries)*BEER_METALLIB_ENTRIES);
 if(!result->bytes||!result->entries){close(fd);[result release];goto refused;}
 memcpy(result->bytes,header,88);at=88;
 while(at<size){ssize_t n=read(fd,result->bytes+at,size-at);if(n<=0)break;at+=(size_t)n;}
 unsigned char extra;int trailing=read(fd,&extra,1)!=0;close(fd);
 if(at!=size||trailing||!beer_metallib_table(result->bytes,size,result->entries,&result->count)){[result release];goto refused;}
 result->length=size;result->crc=crc32_bytes(result->bytes,size);result->owner=[self retain];result->names=(id)CFArrayCreateMutable(NULL,0,kCFTypeArrayCallBacks);
 if(!result->names){[result release];goto refused;}
 for(unsigned i=0;i<result->count;i++){id name=BeerString(result->entries[i].name);CFArrayAppendValue(result->names,name);[name release];}
 char line[1024];snprintf(line,sizeof(line),"BEER_SYSTEM_COMPILED_LIBRARY metadata_loaded file=%s bytes=%lu crc32=%08x functions=%u shader_execution=0\n",text,(unsigned long)size,result->crc,result->count);system_log(line);
 return result;
refused:
 system_log("BEER_SYSTEM_COMPILED_LIBRARY refused invalid_or_unreadable_container\n");
 if(error)*error=BeerSystemCommandError();return nil;
}
- (id)newDepthStencilStateWithDescriptor:(id<BeerDepthDescriptor>)descriptor{
 if(!descriptor)return nil;
 NSUInteger comparison=[descriptor depthCompareFunction];BOOL writes=[descriptor isDepthWriteEnabled];
 BOOL front=inactive_stencil([descriptor frontFaceStencil]),back=inactive_stencil([descriptor backFaceStencil]);
 char line[256];int n=snprintf(line,sizeof(line),"BEER_SYSTEM_DEPTH_STATE compare=%lu writes=%u front_inactive=%u back_inactive=%u\n",(unsigned long)comparison,(unsigned)writes,(unsigned)front,(unsigned)back);
 write(console,line,(size_t)n);system_diagnostic_file(line,(size_t)n);
 if(comparison!=7 || writes || !front || !back){
  const char *failure="BEER_SYSTEM_UNSUPPORTED active depth/stencil configuration\n";
  write(console,failure,strlen(failure));system_diagnostic_file(failure,strlen(failure));return nil;
 }
 BGDepthStencil *state=[BGDepthStencil new];state->owner=[self retain];state->_label=[[descriptor label] copy];return state;
}
@end
@implementation BGCommand (SystemDepthState)
- (id)blitCommandEncoder{
 state=MTLCommandBufferStatusError;
 system_log("BEER_SYSTEM_BLIT unavailable; command marked Error; no GPU blit submitted\n");
 return nil;
}
- (void)setDepthStencilState:(BGDepthStencil *)depth{
 // Every constructible Beer depth state is disabled; Vulkan already disables it.
 if(depth && [depth device]!=[commandQueue device]){state=MTLCommandBufferStatusError;return;}
 trace("setDepthStencilState disabled");
}
@end
static int BeerSystemOpenCommandTransport(void){
 int fd=socket(AF_UNIX,SOCK_STREAM,0);if(fd<0)return -1;
 struct sockaddr_un address;unsigned n=beer_socket_address(&address,BEER_BROKER_PATH);
 if(!n||connect(fd,(const struct sockaddr*)&address,n)){
  char line[128];int count=snprintf(line,sizeof(line),"BEER_SYSTEM_TRANSPORT connect_failed pid=%d\n",getpid());system_diagnostic_file(line,(size_t)count);close(fd);return -1;
 }
 int one=1;setsockopt(fd,0xffff,0x1022,&one,sizeof(one));return fd;
}

@implementation BGDevice (SystemDiagnostics)
- (void)doesNotRecognizeSelector:(SEL)selector {
    char line[384];
    int n=snprintf(line,sizeof(line),"BEER_SYSTEM_UNSUPPORTED device selector=%s\n",sel_getName(selector));
    write(console,line,(size_t)n);
    system_diagnostic_file(line,(size_t)n);
    // Do not invent a successful return for an operation Beer cannot perform.
    exit(86); // Distinguish Beer diagnostics from Apple's EX_CONFIG (78).
}
@end
@implementation BGQueue (SystemPriority)
- (BOOL)setGPUPriority:(NSUInteger)priority{
 char line[160];snprintf(line,sizeof(line),"BEER_SYSTEM_GPU_PRIORITY unavailable requested=%lu; host queue policy unchanged\n",(unsigned long)priority);system_log(line);return NO;
}
- (BOOL)setBackgroundGPUPriority:(NSUInteger)priority{
 char line[160];snprintf(line,sizeof(line),"BEER_SYSTEM_GPU_BACKGROUND_PRIORITY unavailable requested=%lu\n",(unsigned long)priority);system_log(line);return NO;
}
@end
#define CHECKED_OBJECT(CLASS) \
@implementation CLASS (SystemDiagnostics) \
- (void)doesNotRecognizeSelector:(SEL)selector { \
 char line[384];int n=snprintf(line,sizeof(line),"BEER_SYSTEM_UNSUPPORTED " #CLASS " selector=%s\n",sel_getName(selector)); \
 write(console,line,(size_t)n);system_diagnostic_file(line,(size_t)n);exit(86); \
} \
@end
CHECKED_OBJECT(BGFunction)
CHECKED_OBJECT(BGLibrary)
CHECKED_OBJECT(BGTexture)
CHECKED_OBJECT(BGPipeline)
CHECKED_OBJECT(BGCommand)
CHECKED_OBJECT(BGQueue)
CHECKED_OBJECT(BGDepthStencil)
CHECKED_OBJECT(BGCompiledLibrary)
CHECKED_OBJECT(BGCompiledFunction)
__attribute__((visibility("default")))
id BeerCreateSystemDefaultDevice(void) {
    int fd=open("/dev/console",2|0x20000);
    if(fd>=0)BeerGuestSetConsole(fd);
    char line[256];int n=snprintf(line,sizeof(line),"BEER_SYSTEM_PROVIDER pid=%d process=%s\n",getpid(),getprogname());
    write(console,line,(size_t)n);
    system_diagnostic_file(line,(size_t)n);
    trace("SYSTEM_PROVIDER_ENTERED");
    return BeerCreatePrototypeDevice();
}
