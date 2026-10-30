#import <Metal/Metal.h>
#include "vulkan_backend.h"
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <math.h>

static NSError *failure(NSString *text) {
    return [NSError errorWithDomain:@"BeerMetal" code:1 userInfo:[NSDictionary dictionaryWithObject:text forKey:NSLocalizedDescriptionKey]];
}
static void unsupported(NSString *text) { [NSException raise:NSInvalidArgumentException format:@"Beer unsupported: %@",text]; }

@implementation MTLCompileOptions
@synthesize languageVersion=_languageVersion, fastMathEnabled=_fastMathEnabled;
@end
@implementation MTLRenderPipelineColorAttachmentDescriptor
@synthesize pixelFormat=_pixelFormat;
@end
@implementation MTLRenderPipelineColorAttachmentDescriptorArray
- (instancetype)init { if((self=[super init]))_item=[MTLRenderPipelineColorAttachmentDescriptor new];return self; }
- (MTLRenderPipelineColorAttachmentDescriptor *)objectAtIndexedSubscript:(NSUInteger)i { if(i)unsupported(@"multiple color attachments");return _item; }
- (void)dealloc { [_item release];[super dealloc]; }
@end
@implementation MTLRenderPipelineDescriptor
@synthesize vertexFunction=_vertexFunction,fragmentFunction=_fragmentFunction,colorAttachments=_colorAttachments;
- (instancetype)init { if((self=[super init]))_colorAttachments=[MTLRenderPipelineColorAttachmentDescriptorArray new];return self; }
- (void)dealloc { [_vertexFunction release];[_fragmentFunction release];[_colorAttachments release];[super dealloc]; }
@end
@implementation MTLTextureDescriptor
@synthesize width=_width,height=_height,pixelFormat=_pixelFormat,usage=_usage,storageMode=_storageMode;
+ (instancetype)texture2DDescriptorWithPixelFormat:(MTLPixelFormat)f width:(NSUInteger)w height:(NSUInteger)h mipmapped:(BOOL)m {
    if(m)unsupported(@"mipmapped textures");MTLTextureDescriptor *d=[[[self alloc]init]autorelease];d.pixelFormat=f;d.width=w;d.height=h;return d;
}
@end
@implementation MTLRenderPassColorAttachmentDescriptor
@synthesize texture=_texture,loadAction=_loadAction,storeAction=_storeAction,clearColor=_clearColor;
- (void)dealloc { [_texture release];[super dealloc]; }
@end
@implementation MTLRenderPassColorAttachmentDescriptorArray
- (instancetype)init { if((self=[super init]))_item=[MTLRenderPassColorAttachmentDescriptor new];return self; }
- (MTLRenderPassColorAttachmentDescriptor *)objectAtIndexedSubscript:(NSUInteger)i { if(i)unsupported(@"multiple color attachments");return _item; }
- (void)dealloc { [_item release];[super dealloc]; }
@end
@implementation MTLRenderPassDescriptor
@synthesize colorAttachments=_colorAttachments;
- (instancetype)init { if((self=[super init]))_colorAttachments=[MTLRenderPassColorAttachmentDescriptorArray new];return self; }
+ (instancetype)renderPassDescriptor { return [[[self alloc]init]autorelease]; }
- (void)dealloc { [_colorAttachments release];[super dealloc]; }
@end

@interface BeerFunction : NSObject <MTLFunction> { @public NSString *_name,*path,*stage; }
@end
@implementation BeerFunction
- (NSString *)name { return _name; }
- (void)dealloc { [_name release];[path release];[stage release];[super dealloc]; }
@end
@interface BeerLibrary : NSObject <MTLLibrary> { @public NSDictionary *entries; }
@end
@implementation BeerLibrary
- (id<MTLFunction>)newFunctionWithName:(NSString *)name {
    NSDictionary *entry=[entries objectForKey:name];if(!entry)return nil;
    BeerFunction *f=[BeerFunction new];f->_name=[name copy];f->path=[[entry objectForKey:@"spirv"]copy];f->stage=[[entry objectForKey:@"stage"]copy];return f;
}
- (void)dealloc { [entries release];[super dealloc]; }
@end
@interface BeerPipeline : NSObject <MTLRenderPipelineState> { @public BeerFunction *vertex,*fragment; }
@end
@implementation BeerPipeline
- (void)dealloc { [vertex release];[fragment release];[super dealloc]; }
@end
@interface BeerTexture : NSObject <MTLTexture> { @public NSUInteger width,height; NSMutableData *pixels; }
@end
@implementation BeerTexture
- (void)getBytes:(void *)dest bytesPerRow:(NSUInteger)stride fromRegion:(MTLRegion)region mipmapLevel:(NSUInteger)level {
    if(!dest || level || region.origin.z || region.size.depth!=1 || region.origin.x>width || region.origin.y>height || region.size.width>width-region.origin.x || region.size.height>height-region.origin.y || stride<region.size.width*4)
        unsupported(@"invalid texture readback region/stride");
    if(!pixels)unsupported(@"readback before completed rendering");
    for(NSUInteger y=0;y<region.size.height;y++) memcpy((char*)dest+y*stride,(const char*)[pixels bytes]+((y+region.origin.y)*width+region.origin.x)*4,region.size.width*4);
}
- (void)dealloc { [pixels release];[super dealloc]; }
@end
@interface BeerBuffer : NSObject <MTLBuffer> { @public NSMutableData *data; }
@end
@implementation BeerBuffer
- (void *)contents { return [data mutableBytes]; }
- (NSUInteger)length { return data.length; }
- (void)dealloc { [data release];[super dealloc]; }
@end
@interface BeerDevice : NSObject <MTLDevice> { @public BeerVK *vk; BeerPipeline *active; }
@end
@interface BeerCommand : NSObject <MTLCommandBuffer,MTLRenderCommandEncoder> {
    @public BeerDevice *device; BeerPipeline *pipeline; BeerTexture *texture;
    MTLClearColor clear; float angle; uint32_t first,count;
    BeerBuffer *vertexBuffer; NSUInteger bufferOffset; BeerRasterState raster;
    BOOL hasBytes,drawn,ended,encoding,committed; NSError *_error; MTLCommandBufferStatus _status;
}
- (void)fail:(NSString *)text;
@end
@interface BeerQueue : NSObject <MTLCommandQueue> { @public BeerDevice *device; }
@end
@implementation BeerQueue
- (id<MTLCommandBuffer>)commandBuffer { BeerCommand *c=[[[BeerCommand alloc]init]autorelease];c->device=[device retain];return c; }
- (void)dealloc { [device release];[super dealloc]; }
@end
@implementation BeerCommand
- (void)fail:(NSString *)text { if(!_error)_error=[failure(text)retain];_status=MTLCommandBufferStatusError; }
- (NSError *)error { return _error; }
- (MTLCommandBufferStatus)status { return _status; }
- (id<MTLRenderCommandEncoder>)renderCommandEncoderWithDescriptor:(MTLRenderPassDescriptor *)d {
    MTLRenderPassColorAttachmentDescriptor *a=[d.colorAttachments objectAtIndexedSubscript:0];
    if(encoding || committed || ![a.texture isKindOfClass:[BeerTexture class]] || a.loadAction!=MTLLoadActionClear || a.storeAction!=MTLStoreActionStore){[self fail:@"Expected one clear/store pass with a Beer texture"];return nil;}
    texture=[(BeerTexture*)a.texture retain];clear=a.clearColor;encoding=YES;return self;
}
- (void)setRenderPipelineState:(id<MTLRenderPipelineState>)state {
    if(!encoding || ended || ![state isKindOfClass:[BeerPipeline class]]){[self fail:@"Invalid pipeline binding"];return;}
    [pipeline release];pipeline=[(BeerPipeline*)state retain];
}
- (void)setVertexBytes:(const void *)bytes length:(NSUInteger)length atIndex:(NSUInteger)i {
    if(!encoding || ended || !bytes || i || length!=sizeof(float)){[self fail:@"Only a float vertex buffer(0) is implemented"];return;}
    [vertexBuffer release];vertexBuffer=nil;memcpy(&angle,bytes,sizeof(float));hasBytes=YES;
}
- (void)setVertexBuffer:(id<MTLBuffer>)buffer offset:(NSUInteger)offset atIndex:(NSUInteger)i {
    if(!encoding || ended || i || ![buffer isKindOfClass:[BeerBuffer class]] || offset%sizeof(float) || offset>buffer.length || buffer.length-offset<sizeof(float)) {
        [self fail:@"Vertex buffer(0) needs one float at a valid offset"];return;
    }
    [vertexBuffer release];vertexBuffer=[(BeerBuffer*)buffer retain];bufferOffset=offset;hasBytes=YES;
}
- (void)setViewport:(MTLViewport)v {
    if(!encoding || ended || !isfinite(v.originX) || !isfinite(v.originY) || !isfinite(v.width) || !isfinite(v.height) || !isfinite(v.znear) || !isfinite(v.zfar) || v.originX<0 || v.originY<0 || v.width<=0 || v.height<=0 || v.originX+v.width>texture->width || v.originY+v.height>texture->height || v.znear<0 || v.zfar>1 || v.znear>v.zfar) {
        [self fail:@"Viewport is outside the supported render target/depth range"];return;
    }
    raster.has_viewport=1;double values[]={v.originX,v.originY,v.width,v.height,v.znear,v.zfar};memcpy(raster.viewport,values,sizeof(values));
}
- (void)setScissorRect:(MTLScissorRect)r {
    if(!encoding || ended || r.x>texture->width || r.y>texture->height || r.width>texture->width-r.x || r.height>texture->height-r.y) {
        [self fail:@"Scissor rectangle exceeds render target"];return;
    }
    raster.has_scissor=1;raster.scissor[0]=(uint32_t)r.x;raster.scissor[1]=(uint32_t)r.y;raster.scissor[2]=(uint32_t)r.width;raster.scissor[3]=(uint32_t)r.height;
}
- (void)drawPrimitives:(MTLPrimitiveType)type vertexStart:(NSUInteger)start vertexCount:(NSUInteger)n {
    if(!encoding || ended || drawn || !pipeline || !hasBytes || type!=MTLPrimitiveTypeTriangle || start!=0 || n!=3){[self fail:@"This milestone supports one three-vertex triangle draw per pass"];return;}
    first=(uint32_t)start;count=(uint32_t)n;drawn=YES;
}
- (void)endEncoding { if(!encoding || ended)[self fail:@"Invalid endEncoding"];ended=YES; }
- (void)commit {
    if(committed){[self fail:@"Command buffer committed twice"];return;}committed=YES;
    if(_error)return;
    if(!drawn || !ended || !texture){[self fail:@"Incomplete command buffer"];return;}
    char error[2048]={0};uint8_t *pixels=NULL;
    if(device->active!=pipeline) {
        if(!beer_vk_pipeline(device->vk,[pipeline->vertex->path fileSystemRepresentation],[pipeline->fragment->path fileSystemRepresentation],error,sizeof(error))){[self fail:[NSString stringWithUTF8String:error]];return;}
        [device->active release];device->active=[pipeline retain];
    }
    float color[]={(float)clear.red,(float)clear.green,(float)clear.blue,(float)clear.alpha};
    if(vertexBuffer)memcpy(&angle,(const char*)vertexBuffer.contents+bufferOffset,sizeof(float));
    if(!beer_vk_draw(device->vk,(uint32_t)texture->width,(uint32_t)texture->height,color,angle,first,count,&raster,&pixels,error,sizeof(error))){[self fail:[NSString stringWithUTF8String:error]];return;}
    [texture->pixels release];texture->pixels=[[NSMutableData alloc]initWithBytes:pixels length:texture->width*texture->height*4];
    _status=MTLCommandBufferStatusCompleted;
}
- (void)waitUntilCompleted { if(!committed)[self fail:@"waitUntilCompleted before commit"]; }
- (void)dealloc { [device release];[pipeline release];[texture release];[vertexBuffer release];[_error release];[super dealloc]; }
@end
@implementation BeerDevice
- (NSString *)name { return [NSString stringWithUTF8String:beer_vk_name(vk)]; }
- (id<MTLLibrary>)newLibraryWithSource:(NSString *)source options:(MTLCompileOptions *)options error:(NSError **)error {
    if(options && (options.languageVersion!=MTLLanguageVersion1_2 || options.fastMathEnabled)){if(error)*error=failure(@"Only MSL 1.2 subset without fast math is supported");return nil;}
    const char *engine=getenv("BEER_ENGINE"),*tools=getenv("BEER_TOOLCHAIN"),*cache=getenv("BEER_SHADER_CACHE");
    if(!engine || !tools || !cache){if(error)*error=failure(@"Use the Beer launcher to configure the toolchain");return nil;}
    NSString *template=[[NSString stringWithUTF8String:cache]stringByAppendingPathComponent:@"library-XXXXXX"];
    char *temp=strdup([template fileSystemRepresentation]);char *dir=mkdtemp(temp);
    if(!dir){free(temp);if(error)*error=failure(@"Cannot create shader cache directory");return nil;}
    NSString *directory=[NSString stringWithUTF8String:dir];free(temp);
    NSString *input=[directory stringByAppendingPathComponent:@"source.metal"];
    if(![source writeToFile:input atomically:YES encoding:NSUTF8StringEncoding error:error])return nil;
    NSString *root=[NSString stringWithUTF8String:tools];NSTask *task=[[[NSTask alloc]init]autorelease];
    task.launchPath=@"/usr/bin/python3";
    task.arguments=[NSArray arrayWithObjects:[[NSString stringWithUTF8String:engine]stringByAppendingPathComponent:@"tools/msl_to_spirv.py"],input,directory,
        @"--glslang",[root stringByAppendingPathComponent:@"usr/bin/glslangValidator"],@"--validator",[root stringByAppendingPathComponent:@"usr/bin/spirv-val"],nil];
    @try { [task launch];[task waitUntilExit]; }
    @catch(NSException *e){if(error)*error=failure(e.reason);return nil;}
    if(task.terminationStatus){if(error)*error=failure(@"MSL subset compiler rejected the shader; see compiler output");return nil;}
    NSData *data=[NSData dataWithContentsOfFile:[directory stringByAppendingPathComponent:@"manifest.json"]];
    NSDictionary *manifest=[NSJSONSerialization JSONObjectWithData:data options:0 error:error];
    if(!manifest)return nil;
    fprintf(stderr,"BEER_SHADER_SOURCE sha256=%s manifest=%s\n",[[manifest objectForKey:@"source_sha256"]UTF8String],[[directory stringByAppendingPathComponent:@"manifest.json"]fileSystemRepresentation]);
    BeerLibrary *l=[BeerLibrary new];l->entries=[[manifest objectForKey:@"entries"]retain];return l;
}
- (id<MTLRenderPipelineState>)newRenderPipelineStateWithDescriptor:(MTLRenderPipelineDescriptor *)d error:(NSError **)error {
    BeerFunction *v=(BeerFunction*)d.vertexFunction,*f=(BeerFunction*)d.fragmentFunction;
    if(![v isKindOfClass:[BeerFunction class]] || ![f isKindOfClass:[BeerFunction class]] || ![v->stage isEqual:@"vert"] || ![f->stage isEqual:@"frag"] || [d.colorAttachments objectAtIndexedSubscript:0].pixelFormat!=MTLPixelFormatRGBA8Unorm){if(error)*error=failure(@"Invalid pipeline functions/format");return nil;}
    BeerPipeline *p=[BeerPipeline new];p->vertex=[v retain];p->fragment=[f retain];return p;
}
- (id<MTLCommandQueue>)newCommandQueue { BeerQueue *q=[BeerQueue new];q->device=[self retain];return q; }
- (id<MTLTexture>)newTextureWithDescriptor:(MTLTextureDescriptor *)d {
    if(d.pixelFormat!=MTLPixelFormatRGBA8Unorm || d.storageMode!=MTLStorageModeShared || d.usage!=MTLTextureUsageRenderTarget || !d.width || !d.height || d.width>8192 || d.height>8192)return nil;
    BeerTexture *t=[BeerTexture new];t->width=d.width;t->height=d.height;return t;
}
- (id<MTLBuffer>)newBufferWithLength:(NSUInteger)n options:(MTLResourceOptions)options {
    if(options || !n || n>256*1024*1024)return nil;
    BeerBuffer *b=[BeerBuffer new];b->data=[[NSMutableData alloc]initWithLength:n];return b;
}
- (id<MTLBuffer>)newBufferWithBytes:(const void *)bytes length:(NSUInteger)n options:(MTLResourceOptions)options {
    if(!bytes)return nil;id<MTLBuffer>b=[self newBufferWithLength:n options:options];if(b)memcpy(b.contents,bytes,n);return b;
}
- (void)dealloc { [active release];beer_vk_destroy(vk);[super dealloc]; }
@end
id<MTLDevice> MTLCreateSystemDefaultDevice(void) {
    char error[2048]={0};BeerVK *vk=beer_vk_create(error,sizeof(error));
    if(!vk){fprintf(stderr,"BEER_METAL_DEVICE_ERROR: %s\n",error);return nil;}
    BeerDevice *d=[[[BeerDevice alloc]init]autorelease];d->vk=vk;return d;
}
