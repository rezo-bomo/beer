// iOS ARM64 Metal source API subset, using the guest's actual Apple ObjC runtime.
// The rendering implementation is Beer, not Apple's Metal framework/AGX driver.
#import <Metal/Metal.h>
#include "guest_platform.h"
#include "msl_entry.h"

static int console=1;
void BeerGuestSetConsole(int fd){console=fd;}
static void trace(const char *call){
#ifdef BEER_SYSTEM_TRACE
 BEER_SYSTEM_TRACE(call);
#else
 char line[256];int n=snprintf(line,sizeof(line),"BEER_GUEST_METAL_CALL %s\n",call);if(n<=0)return;size_t length=(size_t)n<sizeof(line)?(size_t)n:sizeof(line)-1;write(console,line,length);
#endif
}
static uint32_t crc32_bytes(const unsigned char *p,size_t n){uint32_t c=~0u;for(size_t i=0;i<n;i++){c^=p[i];for(int b=0;b<8;b++)c=(c>>1)^((0u-(c&1))&0xedb88320u);}return ~c;}
static char *base64(const char *text){const char *alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";size_t n=strlen(text),k=0;char *s=malloc((n+2)/3*4+1);if(!s)return NULL;for(size_t i=0;i<n;i+=3){unsigned v=(unsigned char)text[i]<<16;if(i+1<n)v|=(unsigned char)text[i+1]<<8;if(i+2<n)v|=(unsigned char)text[i+2];s[k++]=alphabet[v>>18];s[k++]=alphabet[(v>>12)&63];s[k++]=i+1<n?alphabet[(v>>6)&63]:'=';s[k++]=i+2<n?alphabet[v&63]:'=';}s[k]=0;return s;}
static int submit_and_wait(const char *packet,size_t length,unsigned id){
 int fd=console,complete=0;
#ifdef BEER_OPEN_COMMAND_TRANSPORT
 fd=BEER_OPEN_COMMAND_TRANSPORT();if(fd<0)return 0;
 if(length&&packet[0]=='\n'){packet++;length--;}
#endif
 while(length){ssize_t n=write(fd,packet,length);if(n<=0)goto done;packet+=n;length-=(size_t)n;}
 char line[1024],expected[80],rejected[80];size_t used=0;
 snprintf(expected,sizeof(expected),"BEER_REPLY:%u:OK:",id);snprintf(rejected,sizeof(rejected),"BEER_REPLY:%u:ERROR:",id);
 while(used+1<sizeof(line)){
  char c;if(read(fd,&c,1)!=1)break;
  if(c=='\n'||c=='\r'){line[used]=0;if(strstr(line,expected)){complete=1;break;}if(strstr(line,rejected))break;used=0;}
  else line[used++]=c;
 }
done:
#ifdef BEER_OPEN_COMMAND_TRANSPORT
 close(fd);
#endif
 return complete;
}
#ifdef BEER_SYSTEM_METAL
extern void dispatch_sync_f(void *,void *,void (*)(void *));
extern void *_Block_copy(const void *);
extern void _Block_release(const void *);
struct BeerCompletion {struct BeerCompletion *next;void (^handler)(id<MTLCommandBuffer>);};
struct BeerSubmission {const char *packet;size_t length;unsigned serial;int complete;};
static void submit_on_queue(void *context){
 struct BeerSubmission *request=context;
 trace("submissionQueue execute");
 request->complete=submit_and_wait(request->packet,request->length,request->serial);
}
#endif

#ifndef BEER_SYSTEM_METAL
@implementation MTLCompileOptions
@synthesize languageVersion=_languageVersion,fastMathEnabled=_fastMathEnabled;
@end
@implementation MTLRenderPipelineColorAttachmentDescriptor
@synthesize pixelFormat=_pixelFormat;
@end
@implementation MTLRenderPipelineColorAttachmentDescriptorArray
- (instancetype)init {if((self=[super init]))_item=[MTLRenderPipelineColorAttachmentDescriptor new];return self;}
- (MTLRenderPipelineColorAttachmentDescriptor *)objectAtIndexedSubscript:(NSUInteger)i {return i?nil:_item;}
@end
@implementation MTLRenderPipelineDescriptor
@synthesize vertexFunction=_vertexFunction,fragmentFunction=_fragmentFunction,colorAttachments=_colorAttachments;
- (instancetype)init {if((self=[super init]))_colorAttachments=[MTLRenderPipelineColorAttachmentDescriptorArray new];return self;}
@end
@implementation MTLTextureDescriptor
@synthesize width=_width,height=_height,pixelFormat=_pixelFormat,usage=_usage,storageMode=_storageMode;
+ (instancetype)texture2DDescriptorWithPixelFormat:(MTLPixelFormat)f width:(NSUInteger)w height:(NSUInteger)h mipmapped:(BOOL)m {if(m)return nil;MTLTextureDescriptor *d=[self new];d.pixelFormat=f;d.width=w;d.height=h;return d;}
@end
@implementation MTLRenderPassColorAttachmentDescriptor
@synthesize texture=_texture,loadAction=_loadAction,storeAction=_storeAction,clearColor=_clearColor;
@end
@implementation MTLRenderPassColorAttachmentDescriptorArray
- (instancetype)init {if((self=[super init]))_item=[MTLRenderPassColorAttachmentDescriptor new];return self;}
- (MTLRenderPassColorAttachmentDescriptor *)objectAtIndexedSubscript:(NSUInteger)i {return i?nil:_item;}
@end
@implementation MTLRenderPassDescriptor
@synthesize colorAttachments=_colorAttachments;
- (instancetype)init {if((self=[super init]))_colorAttachments=[MTLRenderPassColorAttachmentDescriptorArray new];return self;}
+ (instancetype)renderPassDescriptor {return [self new];}
@end
#endif // System integration uses Apple's descriptor classes from Metal.framework.

@interface BGFunction : NSObject <MTLFunction> { @public char entry[128];NSString *_name,*_label;NSUInteger kind;BOOL compiled; }
@end
@implementation BGFunction
- (NSString *)name{return _name;}
- (NSUInteger)functionType{return kind;}
- (NSString *)label{return _label;}
- (void)setLabel:(NSString *)value{NSString *copy=[value copy];[_label release];_label=copy;}
- (NSString *)description{char text[256];snprintf(text,sizeof(text),"Beer Metal function name=%s stage=%lu compiled_air=%u",entry,(unsigned long)kind,compiled);return [BeerString(text) autorelease];}
- (NSString *)formattedDescription:(NSUInteger)indent{(void)indent;return [self description];}
- (void)dealloc{[_name release];[_label release];[super dealloc];}
@end
@interface BGLibrary : NSObject <MTLLibrary> { @public char source[8192]; }
@end
@implementation BGLibrary
- (id<MTLFunction>)newFunctionWithName:(NSString *)name {BGFunction *f=[BGFunction new];if(!BeerCString(name,f->entry,sizeof(f->entry))){[f release];return nil;}f->kind=BeerMSLFunctionType(source,f->entry);if(!f->kind){[f release];return nil;}f->_name=[name copy];return f;}
@end
@interface BGPipeline : NSObject <MTLRenderPipelineState> { @public BGFunction *vertex,*fragment;BGLibrary *library; }
@end
@implementation BGPipeline
- (void)dealloc{[vertex release];[fragment release];[library release];[super dealloc];}
@end
@interface BGTexture : NSObject <MTLTexture> { @public NSUInteger width,height;id owner; }
@end
@implementation BGTexture
- (NSUInteger)width{return width;}
- (NSUInteger)height{return height;}
- (NSUInteger)pixelFormat{return MTLPixelFormatRGBA8Unorm;}
- (NSUInteger)storageMode{return MTLStorageModeShared;}
- (id)device{return owner;}
- (void)dealloc{[owner release];[super dealloc];}
- (void)getBytes:(void *)bytes bytesPerRow:(NSUInteger)stride fromRegion:(MTLRegion)region mipmapLevel:(NSUInteger)level {
    (void)bytes;(void)stride;(void)region;(void)level;trace("getBytes UNIMPLEMENTED IN GUEST");exit(77);
}
@end
@class BGQueue;
@interface BGCommand : NSObject <MTLCommandBuffer,MTLRenderCommandEncoder> {
    @public BGPipeline *pipeline;BGTexture *texture;MTLClearColor clear;float angle;
    BGQueue *commandQueue;
    unsigned vertices,first;BOOL hasBytes,drawn,ended,submitted;MTLCommandBufferStatus state;
#ifdef BEER_SYSTEM_METAL
    struct BeerCompletion *handlers,*handlersTail;BOOL handlersFinished;
#endif
}
#ifdef BEER_SYSTEM_METAL
- (void)beerFinish;
#endif
@end
@interface BGQueue : NSObject <MTLCommandQueue> { @public id<MTLDevice> owner; @private NSString *_label;
#ifdef BEER_SYSTEM_METAL
 id _submissionQueue,_completionQueue;
#endif
}
@property (copy) NSString *label;
#ifdef BEER_SYSTEM_METAL
@property (retain) id submissionQueue;
@property (retain) id completionQueue;
#endif
@end
@interface BGDevice : NSObject <MTLDevice> {BGLibrary *library;}
@end
static BGLibrary *lastLibrary;
@implementation BGDevice
- (NSString *)name{return BeerString("Beer iOS guest -> host Vulkan hardware");}
- (BOOL)supportsFamily:(NSUInteger)family{(void)family;trace("supportsFamily (no complete family advertised)");return NO;}
- (BOOL)supportsFeatureSet:(NSUInteger)features{(void)features;trace("supportsFeatureSet (no complete feature set advertised)");return NO;}
- (id<MTLLibrary>)newLibraryWithSource:(NSString *)source options:(MTLCompileOptions *)options error:(NSError **)error {
    trace("newLibraryWithSource");if(error)*error=nil;
    if(options && (options.languageVersion!=MTLLanguageVersion1_2 || options.fastMathEnabled))return nil;
    library=[BGLibrary new];if(!BeerCString(source,library->source,sizeof(library->source)))return nil;
    lastLibrary=library;return library;
}
- (id<MTLRenderPipelineState>)newRenderPipelineStateWithDescriptor:(MTLRenderPipelineDescriptor *)d error:(NSError **)error {
    trace("newRenderPipelineState");if(error)*error=nil;
#ifdef BEER_SYSTEM_PIPELINE_PREFLIGHT
    if(!BEER_SYSTEM_PIPELINE_PREFLIGHT(d,error))return nil;
#endif
    if(!d.vertexFunction || !d.fragmentFunction || [d.colorAttachments objectAtIndexedSubscript:0].pixelFormat!=MTLPixelFormatRGBA8Unorm)return nil;
    BGPipeline *p=[BGPipeline new];p->vertex=(BGFunction*)[d.vertexFunction retain];p->fragment=(BGFunction*)[d.fragmentFunction retain];
#ifdef BEER_PIPELINE_LIBRARY
    p->library=[BEER_PIPELINE_LIBRARY(d) retain];
#else
    p->library=[lastLibrary retain];
#endif
    return p;
}
- (id<MTLCommandQueue>)newCommandQueue{trace("newCommandQueue");BGQueue *q=[BGQueue new];q->owner=[self retain];return q;}
- (id<MTLTexture>)newTextureWithDescriptor:(MTLTextureDescriptor *)d{trace("newTextureWithDescriptor");if(d.pixelFormat!=MTLPixelFormatRGBA8Unorm || !d.width || !d.height || d.width>4096 || d.height>4096 || d.storageMode!=MTLStorageModeShared){char call[192];snprintf(call,sizeof(call),"newTexture refused format=%lu width=%lu height=%lu storage=%lu usage=%lu",(unsigned long)d.pixelFormat,(unsigned long)d.width,(unsigned long)d.height,(unsigned long)d.storageMode,(unsigned long)d.usage);trace(call);return nil;}BGTexture *t=[BGTexture new];t->width=d.width;t->height=d.height;t->owner=[self retain];return t;}
- (id<MTLBuffer>)newBufferWithLength:(NSUInteger)n options:(MTLResourceOptions)o{char call[128];snprintf(call,sizeof(call),"newBufferWithLength refused length=%lu options=%lu",(unsigned long)n,(unsigned long)o);trace(call);return nil;}
- (id<MTLBuffer>)newBufferWithBytes:(const void*)b length:(NSUInteger)n options:(MTLResourceOptions)o{(void)b;char call[128];snprintf(call,sizeof(call),"newBufferWithBytes refused length=%lu options=%lu",(unsigned long)n,(unsigned long)o);trace(call);return nil;}
@end
@implementation BGQueue
@synthesize label=_label;
#ifdef BEER_SYSTEM_METAL
@synthesize submissionQueue=_submissionQueue;
@synthesize completionQueue=_completionQueue;
#endif
- (void)dealloc{
#ifdef BEER_SYSTEM_METAL
 [_submissionQueue release];
 [_completionQueue release];
#endif
 [_label release];[owner release];[super dealloc];
}
- (id<MTLDevice>)device{return owner;}
- (id<MTLCommandBuffer>)commandBuffer {trace("commandBuffer");BGCommand *c=[BGCommand new];c->commandQueue=[self retain];return c;}
@end
@implementation BGCommand
- (void)dealloc{
#ifdef BEER_SYSTEM_METAL
 while(handlers){struct BeerCompletion *next=handlers->next;_Block_release(handlers->handler);free(handlers);handlers=next;}
#endif
 [commandQueue release];[super dealloc];
}
#ifdef BEER_SYSTEM_METAL
struct BeerCompletionRun {BGCommand *command;struct BeerCompletion *handlers;};
static void complete_on_queue(void *context){
 struct BeerCompletionRun *run=context;
 trace("completionQueue execute");
 while(run->handlers){struct BeerCompletion *node=run->handlers;run->handlers=node->next;node->handler(run->command);_Block_release(node->handler);free(node);}
}
- (void)addCompletedHandler:(void (^)(id<MTLCommandBuffer>))handler{
 if(!handler)return;
 @synchronized(self){
  if(submitted){trace("addCompletedHandler after commit rejected");exit(86);}
  struct BeerCompletion *node=malloc(sizeof(*node));if(!node){state=MTLCommandBufferStatusError;return;}
  node->next=NULL;node->handler=_Block_copy(handler);
  if(handlersTail)handlersTail->next=node;else handlers=node;handlersTail=node;
 }
}
- (void)beerFinish{
 struct BeerCompletionRun run={self,NULL};
 @synchronized(self){if(handlersFinished)return;handlersFinished=YES;run.handlers=handlers;handlers=NULL;handlersTail=NULL;}
 if(!run.handlers)return;
 id target=[[commandQueue completionQueue] retain];
 if(target){dispatch_sync_f((void *)target,&run,complete_on_queue);[target release];}
 else complete_on_queue(&run);
}
#endif
- (NSError *)error{
#ifdef BEER_COMMAND_ERROR
 return state==MTLCommandBufferStatusError?BEER_COMMAND_ERROR():nil;
#else
 return nil;
#endif
}
- (MTLCommandBufferStatus)status{return state;}
- (id<MTLRenderCommandEncoder>)renderCommandEncoderWithDescriptor:(MTLRenderPassDescriptor *)d {
    trace("renderCommandEncoderWithDescriptor");MTLRenderPassColorAttachmentDescriptor *a=[d.colorAttachments objectAtIndexedSubscript:0];
    if(a.loadAction!=MTLLoadActionClear || a.storeAction!=MTLStoreActionStore || !a.texture)return nil;texture=(BGTexture*)a.texture;clear=a.clearColor;return self;
}
- (void)setRenderPipelineState:(id<MTLRenderPipelineState>)p{trace("setRenderPipelineState");pipeline=(BGPipeline*)p;}
- (void)setVertexBytes:(const void *)bytes length:(NSUInteger)n atIndex:(NSUInteger)i{trace("setVertexBytes");if(!bytes || n!=4 || i){state=MTLCommandBufferStatusError;return;}memcpy(&angle,bytes,4);hasBytes=YES;}
- (void)setVertexBuffer:(id<MTLBuffer>)buffer offset:(NSUInteger)o atIndex:(NSUInteger)i{(void)buffer;(void)o;(void)i;state=MTLCommandBufferStatusError;}
- (void)setViewport:(MTLViewport)v{(void)v;state=MTLCommandBufferStatusError;}
- (void)setScissorRect:(MTLScissorRect)r{(void)r;state=MTLCommandBufferStatusError;}
- (void)drawPrimitives:(MTLPrimitiveType)t vertexStart:(NSUInteger)s vertexCount:(NSUInteger)n{trace("drawPrimitives");if(t!=MTLPrimitiveTypeTriangle || s || n!=3 || drawn){state=MTLCommandBufferStatusError;return;}first=(unsigned)s;vertices=(unsigned)n;drawn=YES;}
- (void)endEncoding{trace("endEncoding");ended=YES;}
- (void)commit{
    trace("commit");if(submitted){state=MTLCommandBufferStatusError;return;}submitted=YES;
    if(state==MTLCommandBufferStatusError || !ended || !drawn || !hasBytes || !pipeline || !texture){state=MTLCommandBufferStatusError;goto finished;}
    static unsigned serial=0;unsigned requestID=++serial;
    char body[16000],packet[16400];int n;
#ifdef BEER_ENCODE_COMPILED_DRAW
    if(pipeline->vertex->compiled)n=BEER_ENCODE_COMPILED_DRAW(pipeline,texture,&clear,angle,first,vertices,requestID,body,sizeof(body));
    else
#endif
    {
     char *encoded=base64(pipeline->library->source);if(!encoded){state=MTLCommandBufferStatusError;goto finished;}
     n=snprintf(body,sizeof(body),"{\"protocol\":1,\"id\":%u,\"source_b64\":\"%s\",\"vertex\":\"%s\",\"fragment\":\"%s\",\"width\":%lu,\"height\":%lu,\"clear\":[%.9f,%.9f,%.9f,%.9f],\"angle\":%.9f,\"first\":%u,\"count\":%u}",requestID,encoded,pipeline->vertex->entry,pipeline->fragment->entry,(unsigned long)texture->width,(unsigned long)texture->height,clear.red,clear.green,clear.blue,clear.alpha,angle,first,vertices);free(encoded);
    }
    if(n<0 || (size_t)n>=sizeof(body)){state=MTLCommandBufferStatusError;goto finished;}
    int length=snprintf(packet,sizeof(packet),"\nBEER_SUBMIT:%d:%08x:%s\n",n,crc32_bytes((const unsigned char*)body,(size_t)n),body);
    // Completion still requires the host's Vulkan fence acknowledgement.
    int complete;
#ifdef BEER_SYSTEM_METAL
    // Apple's private queue setter selects a dispatch queue for submissions.
    // Execute the real transport/fence wait on that queue, preserving ordering.
    id target=[[commandQueue submissionQueue] retain];
    if(target){struct BeerSubmission request={packet,(size_t)length,requestID,0};dispatch_sync_f((void *)target,&request,submit_on_queue);complete=request.complete;[target release];}
    else complete=submit_and_wait(packet,(size_t)length,requestID);
#else
    complete=submit_and_wait(packet,(size_t)length,requestID);
#endif
    state=complete?MTLCommandBufferStatusCompleted:MTLCommandBufferStatusError;
finished:
#ifdef BEER_SYSTEM_METAL
    [self beerFinish];
#else
    ;
#endif
}
- (void)waitUntilCompleted{trace("waitUntilCompleted");if(!submitted)state=MTLCommandBufferStatusError;}
@end
id<MTLDevice> MTLCreateSystemDefaultDevice(void){trace("MTLCreateSystemDefaultDevice");return [BGDevice new];}
