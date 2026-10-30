// Calls the actual Apple Metal.framework export. This is a render probe, not UI.
#import <Metal/Metal.h>
#include "../guest_platform.h"
#include "shader_source.h"
extern char *dlerror(void);
extern int posix_spawn(int*,const char*,const void*,const void*,char*const[],char*const[]),waitpid(int,int*,int);
extern int proc_listallpids(void*,int);extern int proc_name(int,void*,unsigned);
extern unsigned getuid(void);
extern void *dispatch_queue_create(const char *,void *);
extern void dispatch_release(void *);
extern void dispatch_queue_set_specific(void *,const void *,void *,void (*)(void *));
extern void *dispatch_get_specific(const void *);
static char completion_key;
@interface MTLDepthStencilDescriptor : NSObject
@property NSUInteger depthCompareFunction;
@property(getter=isDepthWriteEnabled) BOOL depthWriteEnabled;
@end
@interface MTLFunctionConstantValues : NSObject
- (void)setConstantValue:(const void *)bytes type:(NSUInteger)type atIndex:(NSUInteger)index;
- (void)setConstantValue:(const void *)bytes type:(NSUInteger)type withName:(NSString *)name;
@end
@protocol BeerSpecializedLibrary
- (id)newFunctionWithName:(NSString *)name constantValues:(id)values error:(NSError **)error;
@end
@protocol BeerDepthDevice
- (id)newDepthStencilStateWithDescriptor:(MTLDepthStencilDescriptor *)descriptor;
- (BOOL)supportsMemorylessRenderTargets;
@end
@protocol BeerDepthEncoder
- (void)setDepthStencilState:(id)state;
@end
static int output;
static void say(const char*s){write(output,s,strlen(s));}
@protocol BeerQueueMetadata
@property (copy) NSString *label;
@property (readonly) id<MTLDevice> device;
@property (retain) id submissionQueue;
@property (retain) id completionQueue;
- (BOOL)setGPUPriority:(NSUInteger)priority;
@end
@protocol BeerCommandCompletion
- (void)addCompletedHandler:(void (^)(id<MTLCommandBuffer>))handler;
- (id)blitCommandEncoder;
@end
@protocol BeerLibraryInspection
- (id)newLibraryWithFile:(NSString *)path error:(NSError **)error;
- (id)functionNames;
- (NSUInteger)count;
- (NSUInteger)functionType;
@end
static int library_probe(id device){
 NSError *error=nil;id<MTLLibrary> library=[(id<BeerLibraryInspection>)device newLibraryWithFile:BeerString("/System/Library/Frameworks/QuartzCore.framework/default.metallib") error:&error];
 if(!library||error||[(id<BeerLibraryInspection>)[(id<BeerLibraryInspection>)library functionNames] count]!=123)return 22;
 id<MTLFunction> vertex=[library newFunctionWithName:BeerString("fixed_vert_lph_spc")];
 id<MTLFunction> fragment=[library newFunctionWithName:BeerString("fixed_frag_lph_cph")];
 if(!vertex||!fragment||[(id<BeerLibraryInspection>)vertex functionType]!=1||[(id<BeerLibraryInspection>)fragment functionType]!=2)return 23;
 if([library newFunctionWithName:BeerString("beer_missing_compiled_function")])return 24;
 MTLRenderPipelineDescriptor *desc=[MTLRenderPipelineDescriptor new];desc.vertexFunction=vertex;desc.fragmentFunction=fragment;
 [desc.colorAttachments objectAtIndexedSubscript:0].pixelFormat=MTLPixelFormatRGBA8Unorm;
 if([device newRenderPipelineStateWithDescriptor:desc error:&error]||!error)return 25;
 [vertex release];[fragment release];[desc release];[library release];
 say("BEER_SYSTEM_COMPILED_LIBRARY PASS 123 names; stage metadata; unknown entry refused; unimplemented pipeline returns NSError; NOT_UI_RENDERING\n");return 0;
}
#include "service_diagnostics.h"
static void system_state_probe(void){
 beer_job_diagnostic("dev.beer.system-probe",0);beer_job_diagnostic("dev.beer.metal-broker",0);
 beer_job_diagnostic("com.apple.backboardd",1);beer_job_diagnostic("com.apple.SpringBoard",0);beer_job_diagnostic("com.apple.lsd",0);
 int pids[512];int count=proc_listallpids(pids,sizeof(pids));if(count>512)count=512;
 for(int i=0;i<count;i++){char name[128]={0},line[200];if(proc_name(pids[i],name,sizeof(name))>0){int n=snprintf(line,sizeof(line),"BEER_SYSTEM_PROCESS pid=%d name=%s\n",pids[i],name);write(output,line,(size_t)n);}}
}
static int render_probe(id<MTLDevice> device,id<MTLCommandQueue> queue,unsigned compiled){
 say("BEER_SYSTEM_RENDER_PROBE BEGIN; NOT_SYSTEM_UI\n");
 MTLDepthStencilDescriptor *depth_descriptor=[MTLDepthStencilDescriptor new];depth_descriptor.depthCompareFunction=1;
 if([(id<BeerDepthDevice>)device newDepthStencilStateWithDescriptor:depth_descriptor])return 18;
 depth_descriptor.depthCompareFunction=7;depth_descriptor.depthWriteEnabled=NO;
 id depth=[(id<BeerDepthDevice>)device newDepthStencilStateWithDescriptor:depth_descriptor];[depth_descriptor release];
 if(!depth||[(id<BeerQueueMetadata>)depth device]!=device){say("BEER_SYSTEM_DEPTH_STATE FAIL\n");return 19;}
 MTLCompileOptions *options=[MTLCompileOptions new];options.languageVersion=MTLLanguageVersion1_2;options.fastMathEnabled=NO;
 id<MTLLibrary> library=compiled?[(id<BeerLibraryInspection>)device newLibraryWithFile:BeerString(compiled==3?"/usr/share/beer-half.metallib":"/usr/share/beer-rotating.metallib") error:NULL]:[device newLibraryWithSource:BeerString(beer_shader_source) options:options error:NULL];
 if(!library){say("BEER_SYSTEM_RENDER_PROBE FAIL library\n");return 5;}
 MTLRenderPipelineDescriptor *desc=[MTLRenderPipelineDescriptor new];
 if(compiled==3){desc.vertexFunction=[library newFunctionWithName:BeerString("beer_vertex")];desc.fragmentFunction=[library newFunctionWithName:BeerString("beer_fragment")];}
 else if(compiled){
  MTLFunctionConstantValues *values=[MTLFunctionConstantValues new];unsigned char mode=compiled==2,optional=0;
  if(compiled==2){[values setConstantValue:&mode type:53 withName:BeerString("beer_mode")];[values setConstantValue:&optional type:49 withName:BeerString("beer_optional")];}
  else{[values setConstantValue:&mode type:53 atIndex:7];[values setConstantValue:&optional type:49 atIndex:8];}
  desc.vertexFunction=[(id<BeerSpecializedLibrary>)library newFunctionWithName:BeerString("beer_vertex") constantValues:values error:NULL];
  desc.fragmentFunction=[(id<BeerSpecializedLibrary>)library newFunctionWithName:BeerString("beer_fragment") constantValues:values error:NULL];[values release];
 }else{desc.vertexFunction=[library newFunctionWithName:BeerString("triangleVertex")];desc.fragmentFunction=[library newFunctionWithName:BeerString("triangleFragment")];}
 [desc.colorAttachments objectAtIndexedSubscript:0].pixelFormat=MTLPixelFormatRGBA8Unorm;
 id<MTLRenderPipelineState> pipeline=[device newRenderPipelineStateWithDescriptor:desc error:NULL];
 MTLTextureDescriptor *td=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:compiled==2?384:512 height:compiled==2?256:512 mipmapped:NO];td.usage=MTLTextureUsageRenderTarget;td.storageMode=MTLStorageModeShared;
 id<MTLTexture> texture=[device newTextureWithDescriptor:td];
 if(!pipeline||!texture){say("BEER_SYSTEM_RENDER_PROBE FAIL setup\n");return 6;}
 for(unsigned frame=0;frame<3;frame++){
  say("BEER_SYSTEM_RENDER_PROBE creating render pass\n");
  float angle=frame*1.57079632679f;MTLRenderPassDescriptor *pass=[MTLRenderPassDescriptor renderPassDescriptor];
  say("BEER_SYSTEM_RENDER_PROBE configuring attachment\n");
  MTLRenderPassColorAttachmentDescriptor *color=[pass.colorAttachments objectAtIndexedSubscript:0];color.texture=texture;color.loadAction=MTLLoadActionClear;color.storeAction=MTLStoreActionStore;color.clearColor=MTLClearColorMake(.025,.03,.04,1);
  say("BEER_SYSTEM_RENDER_PROBE creating command buffer\n");
  id<MTLCommandBuffer> cmd=[queue commandBuffer];id<MTLRenderCommandEncoder> encoder=[cmd renderCommandEncoderWithDescriptor:pass];
  [(id<BeerDepthEncoder>)encoder setDepthStencilState:depth];
  __block unsigned completed=0,bad_completion=0;
  for(unsigned order=0;order<2;order++)[(id<BeerCommandCompletion>)cmd addCompletedHandler:^(id<MTLCommandBuffer> finished){
   if(finished!=cmd||finished.status!=MTLCommandBufferStatusCompleted||finished.error||dispatch_get_specific(&completion_key)!=&completion_key||completed!=order)bad_completion++;
   completed++;
  }];
  [encoder setRenderPipelineState:pipeline];[encoder setVertexBytes:&angle length:sizeof(angle) atIndex:0];[encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];[encoder endEncoding];[cmd commit];[cmd waitUntilCompleted];
  if(cmd.status!=MTLCommandBufferStatusCompleted){say("BEER_SYSTEM_RENDER_PROBE FAIL command\n");return 7;}
  if(completed!=2||bad_completion){say("BEER_SYSTEM_COMPLETION_QUEUE FAIL callback status/context/order\n");return 14;}
  char line[200];int n=snprintf(line,sizeof(line),"BEER_SYSTEM_RENDER_PROBE FRAME_COMPLETE frame=%u compiled_mode=%u HOST_GPU_ACKNOWLEDGED\n",frame,compiled);write(output,line,(size_t)n);
 }
 [depth release];say("BEER_SYSTEM_DEPTH_STATE PASS disabled state rendered; active comparison refused\n");
 say("BEER_SYSTEM_RENDER_PROBE PASS; NOT_SYSTEM_UI\n");return 0;
}
int main(void){
 output=1;say("BEER_SYSTEM_PROBE MAIN_ENTERED; NOT_SYSTEM_UI\n");
 sleep(3);int fd=open("/dev/console",2|0x20000);if(fd>=0)output=fd;
 say("BEER_SYSTEM_PROBE CONSOLE_READY\n");
 char identity[128];int identity_n=snprintf(identity,sizeof(identity),"BEER_SYSTEM_PROBE_IDENTITY pid=%d uid=%u\n",getpid(),getuid());write(output,identity,(size_t)identity_n);
 say("BEER_SYSTEM_PROBE AppleMetalFactoryCall begin; NOT_SYSTEM_UI\n");
 id<MTLDevice>device=MTLCreateSystemDefaultDevice();
 if(!device){say("BEER_SYSTEM_PROBE FAIL device=nil\n");char *error=dlerror();if(error){say(error);say("\n");}return 2;}
 char text[256];if(!BeerCString([device name],text,sizeof(text)))return 3;
 say("BEER_SYSTEM_PROBE DEVICE ");say(text);say("\n");
 if([(id<BeerDepthDevice>)device supportsMemorylessRenderTargets])return 20;
 say("BEER_SYSTEM_CAPABILITY PASS memoryless render targets not advertised\n");
 id<MTLCommandQueue> queue=[device newCommandQueue];if(!queue){say("BEER_SYSTEM_PROBE FAIL queue=nil\n");return 4;}
 if([(id<BeerQueueMetadata>)queue setGPUPriority:1])return 26;
 say("BEER_SYSTEM_GPU_PRIORITY PASS unsupported priority change returns NO\n");
 if([(id<BeerQueueMetadata>)queue device]!=device){say("BEER_SYSTEM_QUEUE_DEVICE FAIL\n");return 10;}
 id queue_label=BeerString("Beer queue metadata test");[(id<BeerQueueMetadata>)queue setLabel:queue_label];[queue_label release];
 if(!BeerCString([(id<BeerQueueMetadata>)queue label],text,sizeof(text))||strcmp(text,"Beer queue metadata test")){say("BEER_SYSTEM_QUEUE_LABEL FAIL\n");return 8;}
 [(id<BeerQueueMetadata>)queue setLabel:nil];if([(id<BeerQueueMetadata>)queue label])return 9;
 say("BEER_SYSTEM_QUEUE_LABEL PASS copied label survives caller release; nil clears\n");
 void *submission=dispatch_queue_create("dev.beer.probe.submission",NULL);if(!submission)return 11;
 [(id<BeerQueueMetadata>)queue setSubmissionQueue:(id)submission];dispatch_release(submission);
 if(![(id<BeerQueueMetadata>)queue submissionQueue])return 12;
 say("BEER_SYSTEM_SUBMISSION_QUEUE SET retained after caller release\n");
 void *completion=dispatch_queue_create("dev.beer.probe.completion",NULL);if(!completion)return 15;
 dispatch_queue_set_specific(completion,&completion_key,&completion_key,NULL);
 [(id<BeerQueueMetadata>)queue setCompletionQueue:(id)completion];dispatch_release(completion);
 if(![(id<BeerQueueMetadata>)queue completionQueue])return 16;
 __block unsigned failure_callbacks=0;
 id<MTLCommandBuffer> rejected=[queue commandBuffer];
 if([(id<BeerCommandCompletion>)rejected blitCommandEncoder])return 27;
 [(id<BeerCommandCompletion>)rejected addCompletedHandler:^(id<MTLCommandBuffer> finished){
  if(finished==rejected&&finished.status==MTLCommandBufferStatusError&&finished.error&&dispatch_get_specific(&completion_key)==&completion_key)failure_callbacks++;
 }];
 [rejected commit];[rejected waitUntilCompleted];
 if(rejected.status!=MTLCommandBufferStatusError||failure_callbacks!=1)return 21;
 say("BEER_SYSTEM_COMPLETION_ERROR PASS rejected command callback reports error without GPU submission\n");
 for(unsigned mode=0;mode<4;mode++){int rendered=render_probe(device,queue,mode);if(rendered)return rendered;}
 [(id<BeerQueueMetadata>)queue setSubmissionQueue:nil];
 if([(id<BeerQueueMetadata>)queue submissionQueue])return 13;
 say("BEER_SYSTEM_SUBMISSION_QUEUE PASS GPU submissions completed; nil clears\n");
 [(id<BeerQueueMetadata>)queue setCompletionQueue:nil];if([(id<BeerQueueMetadata>)queue completionQueue])return 17;
 say("BEER_SYSTEM_COMPLETION_QUEUE PASS ordered callbacks on selected queue after GPU ACK; nil clears\n");
 say("BEER_SYSTEM_PROBE FACTORY_AND_QUEUE_OK; RENDER_PROBE_COMPLETED\n");
 int inspected=library_probe(device);if(inspected)return inspected;
 // Process enumeration can wait behind busy/crashing system services. Keep it
 // after rendering so it cannot block the graphics proof itself.
 system_state_probe();return 0;
}
