// Metal API fixture. Runs on Apple Metal or the Beer source-compatible Linux frontend.
// No software/OpenGL/Vulkan fallback is present in this test application.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

static NSString *const shader = @"#include <metal_stdlib>\n"
"using namespace metal;\n"
"struct Varyings { float4 position [[position]]; float4 color; };\n"
"vertex Varyings triangleVertex(uint vid [[vertex_id]], constant float& a [[buffer(0)]]) {\n"
"  const float2 p[3] = {float2(-0.65,-0.5),float2(0.65,-0.5),float2(0.0,0.7)};\n"
"  const float4 c[3] = {float4(1,0,0,1),float4(0,1,0,1),float4(0,0,1,1)};\n"
"  float2 v=p[vid]; float cs=cos(a), sn=sin(a);\n"
"  Varyings o; o.position=float4(cs*v.x-sn*v.y,sn*v.x+cs*v.y,0,1); o.color=c[vid]; return o;\n"
"}\n"
"fragment float4 triangleFragment(Varyings in [[stage_in]]) { return in.color; }\n";

int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc != 2) {
            fprintf(stderr, "Usage: beer-metal-triangle OUTPUT_DIRECTORY\n");
            return 2;
        }
        NSString *output = [NSString stringWithUTF8String:argv[1]];
        NSError *error = nil;
        if (![[NSFileManager defaultManager] createDirectoryAtPath:output withIntermediateDirectories:YES attributes:nil error:&error]) {
            NSLog(@"BEER_METAL_TRIANGLE_FAIL output directory: %@", error);
            return 1;
        }
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) {
            fprintf(stderr, "BEER_METAL_TRIANGLE_UNAVAILABLE: MTLCreateSystemDefaultDevice returned nil\n");
            return 77;
        }
        NSLog(@"BEER_METAL_TRIANGLE_DEVICE %@", device.name);
        MTLCompileOptions *options = [MTLCompileOptions new];
        options.languageVersion = MTLLanguageVersion1_2;
        options.fastMathEnabled = NO;
        id<MTLLibrary> library = [device newLibraryWithSource:shader options:options error:&error];
        if (!library) { NSLog(@"BEER_METAL_TRIANGLE_FAIL shader: %@", error); return 1; }
        MTLRenderPipelineDescriptor *pipelineDesc = [MTLRenderPipelineDescriptor new];
        pipelineDesc.vertexFunction = [library newFunctionWithName:@"triangleVertex"];
        pipelineDesc.fragmentFunction = [library newFunctionWithName:@"triangleFragment"];
        [pipelineDesc.colorAttachments objectAtIndexedSubscript:0].pixelFormat = MTLPixelFormatRGBA8Unorm;
        id<MTLRenderPipelineState> pipeline = [device newRenderPipelineStateWithDescriptor:pipelineDesc error:&error];
        id<MTLCommandQueue> queue = [device newCommandQueue];
        if (!pipeline || !queue) { NSLog(@"BEER_METAL_TRIANGLE_FAIL pipeline/queue: %@", error); return 1; }
        const NSUInteger width = 512, height = 512, rowBytes = width * 4;
        MTLTextureDescriptor *textureDesc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:width height:height mipmapped:NO];
        textureDesc.usage = MTLTextureUsageRenderTarget;
        textureDesc.storageMode = MTLStorageModeShared;
        id<MTLTexture> texture = [device newTextureWithDescriptor:textureDesc];
        uint8_t *pixels = malloc(rowBytes * height);
        if (!texture || !pixels) { fprintf(stderr, "BEER_METAL_TRIANGLE_FAIL allocation\n"); free(pixels); return 1; }
        BOOL live = getenv("BEER_TRIANGLE_LIVE") != NULL;
        unsigned frames = live ? 0 : 3;
        if (getenv("BEER_FRAMES")) frames = (unsigned)strtoul(getenv("BEER_FRAMES"), NULL, 10);
        uint64_t previousHash = 0;
        for (unsigned frame = 0; !frames || frame < frames; frame++) {
          @autoreleasepool {
            struct timespec started; clock_gettime(CLOCK_MONOTONIC, &started);
            float angle = live ? frame * 0.025f : frame * (float)M_PI_2;
            MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
            [pass.colorAttachments objectAtIndexedSubscript:0].texture = texture;
            [pass.colorAttachments objectAtIndexedSubscript:0].loadAction = MTLLoadActionClear;
            [pass.colorAttachments objectAtIndexedSubscript:0].storeAction = MTLStoreActionStore;
            [pass.colorAttachments objectAtIndexedSubscript:0].clearColor = MTLClearColorMake(0.025, 0.03, 0.04, 1.0);
            id<MTLCommandBuffer> command = [queue commandBuffer];
            id<MTLRenderCommandEncoder> encoder = [command renderCommandEncoderWithDescriptor:pass];
            if (!command || !encoder) { fprintf(stderr, "BEER_METAL_TRIANGLE_FAIL command/encoder\n"); free(pixels); return 1; }
            [encoder setRenderPipelineState:pipeline];
            [encoder setVertexBytes:&angle length:sizeof(angle) atIndex:0];
            [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
            [encoder endEncoding];
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted || command.error) {
                NSLog(@"BEER_METAL_TRIANGLE_FAIL command: %@", command.error);
                free(pixels); return 1;
            }
            [texture getBytes:pixels bytesPerRow:rowBytes fromRegion:MTLRegionMake2D(0,0,width,height) mipmapLevel:0];
            const uint8_t *center = pixels + (height/2) * rowBytes + (width/2) * 4;
            const uint8_t *corner = pixels;
            BOOL centerOK = abs((int)center[0]-74) <= 5 && abs((int)center[1]-74) <= 5 && abs((int)center[2]-106) <= 5 && center[3] == 255;
            BOOL cornerOK = abs((int)corner[0]-6) <= 2 && abs((int)corner[1]-8) <= 2 && abs((int)corner[2]-10) <= 2 && corner[3] == 255;
            uint64_t hash = UINT64_C(14695981039346656037);
            for (NSUInteger i = 0; i < rowBytes * height; i++) hash = (hash ^ pixels[i]) * UINT64_C(1099511628211);
            if (!centerOK || !cornerOK || (frame && hash == previousHash)) {
                fprintf(stderr, "BEER_METAL_TRIANGLE_FAIL frame=%u center=%u,%u,%u corner=%u,%u,%u\n", frame, center[0],center[1],center[2],corner[0],corner[1],corner[2]);
                free(pixels); return 1;
            }
            previousHash = hash;
            BOOL save = !live || frame == 0 || frame == 30 || frame == 60 || frame == 90;
            if (save) {
            NSString *path = [output stringByAppendingPathComponent:[NSString stringWithFormat:@"frame-%u.ppm", frame]];
            FILE *file = fopen(path.fileSystemRepresentation, "wb");
            if (!file) { perror("frame output"); free(pixels); return 1; }
            fprintf(file, "P6\n%lu %lu\n255\n", (unsigned long)width, (unsigned long)height);
            BOOL writeOK = YES;
            for (NSUInteger i = 0; i < width * height; i++) if (fwrite(pixels + i*4, 1, 3, file) != 3) { writeOK = NO; break; }
            if (fclose(file) != 0 || !writeOK) { fprintf(stderr, "BEER_METAL_TRIANGLE_FAIL writing frame\n"); free(pixels); return 1; }
            }
            if (!live || frame % 60 == 0) {
                printf("BEER_METAL_TRIANGLE_FRAME frame=%u radians=%.4f hash=%016llx PASS\n", frame, angle, (unsigned long long)hash);
                fflush(stdout);
            }
            if (live) {
                struct timespec now; clock_gettime(CLOCK_MONOTONIC, &now);
                double elapsed = (now.tv_sec-started.tv_sec) + (now.tv_nsec-started.tv_nsec)*1e-9;
                if (elapsed < 1.0/60) usleep((useconds_t)((1.0/60-elapsed)*1e6));
            }
          }
        }
        free(pixels);
        printf("BEER_METAL_TRIANGLE_PASS: %u Metal renders, verified pixels, distinct rotated frames\n", frames);
        return 0;
    }
}
