// Beer: deliberately small source-compatible Metal API subset, backed by Vulkan.
// This is not Apple's framework and does not implement its binary ABI.
#pragma once
#import <Foundation/Foundation.h>
#include <stdint.h>

typedef NS_ENUM(NSUInteger, MTLPixelFormat) { MTLPixelFormatRGBA8Unorm = 70 };
typedef NS_ENUM(NSUInteger, MTLStorageMode) { MTLStorageModeShared = 0 };
typedef NS_OPTIONS(NSUInteger, MTLTextureUsage) { MTLTextureUsageRenderTarget = 4 };
typedef NS_OPTIONS(NSUInteger, MTLResourceOptions) { MTLResourceStorageModeShared = 0 };
typedef NS_ENUM(NSUInteger, MTLLoadAction) { MTLLoadActionDontCare = 0, MTLLoadActionLoad = 1, MTLLoadActionClear = 2 };
typedef NS_ENUM(NSUInteger, MTLStoreAction) { MTLStoreActionDontCare = 0, MTLStoreActionStore = 1 };
typedef NS_ENUM(NSUInteger, MTLPrimitiveType) { MTLPrimitiveTypeTriangle = 3 };
typedef NS_ENUM(NSUInteger, MTLLanguageVersion) { MTLLanguageVersion1_2 = 0x10002 };
typedef NS_ENUM(NSUInteger, MTLCommandBufferStatus) {
    MTLCommandBufferStatusNotEnqueued = 0, MTLCommandBufferStatusCompleted = 4, MTLCommandBufferStatusError = 5
};
typedef struct { double red, green, blue, alpha; } MTLClearColor;
static inline MTLClearColor MTLClearColorMake(double r,double g,double b,double a) { return (MTLClearColor){r,g,b,a}; }
typedef struct { NSUInteger x,y,z; } MTLOrigin;
typedef struct { NSUInteger width,height,depth; } MTLSize;
typedef struct { MTLOrigin origin; MTLSize size; } MTLRegion;
static inline MTLRegion MTLRegionMake2D(NSUInteger x,NSUInteger y,NSUInteger w,NSUInteger h) { return (MTLRegion){{x,y,0},{w,h,1}}; }
typedef struct { double originX,originY,width,height,znear,zfar; } MTLViewport;
typedef struct { NSUInteger x,y,width,height; } MTLScissorRect;

@protocol MTLBuffer <NSObject>
@property(readonly) void *contents;
@property(readonly) NSUInteger length;
@end

@protocol MTLFunction <NSObject>
@property(readonly) NSString *name;
@end
@protocol MTLLibrary <NSObject>
- (id<MTLFunction>)newFunctionWithName:(NSString *)name;
@end
@protocol MTLRenderPipelineState <NSObject>
@end
@protocol MTLTexture <NSObject>
- (void)getBytes:(void *)bytes bytesPerRow:(NSUInteger)rowBytes fromRegion:(MTLRegion)region mipmapLevel:(NSUInteger)level;
@end

@interface MTLCompileOptions : NSObject { MTLLanguageVersion _languageVersion; BOOL _fastMathEnabled; }
@property MTLLanguageVersion languageVersion;
@property BOOL fastMathEnabled;
@end
@interface MTLRenderPipelineColorAttachmentDescriptor : NSObject { MTLPixelFormat _pixelFormat; }
@property MTLPixelFormat pixelFormat;
@end
@interface MTLRenderPipelineColorAttachmentDescriptorArray : NSObject { MTLRenderPipelineColorAttachmentDescriptor *_item; }
- (MTLRenderPipelineColorAttachmentDescriptor *)objectAtIndexedSubscript:(NSUInteger)index;
@end
@interface MTLRenderPipelineDescriptor : NSObject {
    id<MTLFunction> _vertexFunction, _fragmentFunction;
    MTLRenderPipelineColorAttachmentDescriptorArray *_colorAttachments;
}
@property(retain) id<MTLFunction> vertexFunction;
@property(retain) id<MTLFunction> fragmentFunction;
@property(readonly) MTLRenderPipelineColorAttachmentDescriptorArray *colorAttachments;
@end
@interface MTLTextureDescriptor : NSObject {
    NSUInteger _width, _height; MTLPixelFormat _pixelFormat; MTLTextureUsage _usage; MTLStorageMode _storageMode;
}
@property NSUInteger width, height;
@property MTLPixelFormat pixelFormat;
@property MTLTextureUsage usage;
@property MTLStorageMode storageMode;
+ (instancetype)texture2DDescriptorWithPixelFormat:(MTLPixelFormat)format width:(NSUInteger)width height:(NSUInteger)height mipmapped:(BOOL)mipmapped;
@end
@interface MTLRenderPassColorAttachmentDescriptor : NSObject {
    id<MTLTexture> _texture; MTLLoadAction _loadAction; MTLStoreAction _storeAction; MTLClearColor _clearColor;
}
@property(retain) id<MTLTexture> texture;
@property MTLLoadAction loadAction;
@property MTLStoreAction storeAction;
@property MTLClearColor clearColor;
@end
@interface MTLRenderPassColorAttachmentDescriptorArray : NSObject { MTLRenderPassColorAttachmentDescriptor *_item; }
- (MTLRenderPassColorAttachmentDescriptor *)objectAtIndexedSubscript:(NSUInteger)index;
@end
@interface MTLRenderPassDescriptor : NSObject { MTLRenderPassColorAttachmentDescriptorArray *_colorAttachments; }
@property(readonly) MTLRenderPassColorAttachmentDescriptorArray *colorAttachments;
+ (instancetype)renderPassDescriptor;
@end
@protocol MTLRenderCommandEncoder <NSObject>
- (void)setRenderPipelineState:(id<MTLRenderPipelineState>)state;
- (void)setVertexBytes:(const void *)bytes length:(NSUInteger)length atIndex:(NSUInteger)index;
- (void)setVertexBuffer:(id<MTLBuffer>)buffer offset:(NSUInteger)offset atIndex:(NSUInteger)index;
- (void)setViewport:(MTLViewport)viewport;
- (void)setScissorRect:(MTLScissorRect)rect;
- (void)drawPrimitives:(MTLPrimitiveType)type vertexStart:(NSUInteger)start vertexCount:(NSUInteger)count;
- (void)endEncoding;
@end
@protocol MTLCommandBuffer <NSObject>
@property(readonly) MTLCommandBufferStatus status;
@property(readonly) NSError *error;
- (id<MTLRenderCommandEncoder>)renderCommandEncoderWithDescriptor:(MTLRenderPassDescriptor *)descriptor;
- (void)commit;
- (void)waitUntilCompleted;
@end
@protocol MTLCommandQueue <NSObject>
- (id<MTLCommandBuffer>)commandBuffer;
@end
@protocol MTLDevice <NSObject>
@property(readonly) NSString *name;
- (id<MTLLibrary>)newLibraryWithSource:(NSString *)source options:(MTLCompileOptions *)options error:(NSError **)error;
- (id<MTLRenderPipelineState>)newRenderPipelineStateWithDescriptor:(MTLRenderPipelineDescriptor *)descriptor error:(NSError **)error;
- (id<MTLCommandQueue>)newCommandQueue;
- (id<MTLTexture>)newTextureWithDescriptor:(MTLTextureDescriptor *)descriptor;
- (id<MTLBuffer>)newBufferWithBytes:(const void *)bytes length:(NSUInteger)length options:(MTLResourceOptions)options;
- (id<MTLBuffer>)newBufferWithLength:(NSUInteger)length options:(MTLResourceOptions)options;
@end
id<MTLDevice> MTLCreateSystemDefaultDevice(void);
