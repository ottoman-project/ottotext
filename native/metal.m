#import <Metal/Metal.h>
#include "platform.h"
#include "atlas_abi.h"
#include "atlas_source.h"

typedef struct { float x,y,w,h,u,v,spare[2],ink[4]; } Instance;
typedef struct { NSInteger page; NSUInteger first,count; } Batch;
@interface OTMetal : NSObject {
@public
    id<MTLDevice> device;
    id<MTLCommandQueue> queue;
    id<MTLRenderPipelineState> pipeline, images;
    id<MTLTexture> target;
    NSMutableArray<id<MTLTexture>> *pages;
    NSMutableData *instances, *batches;
    id<MTLBuffer> vertices;
}
@end
@implementation OTMetal
@end
static OTMetal *metal(OTGPU *g) { return (__bridge OTMetal *)(void *)g; }
OTGPU *ot_gpu_create(void) {
    @autoreleasepool {
        OTMetal *m = [OTMetal new];
        m->device = MTLCreateSystemDefaultDevice();
        if (!m->device || ![m->device supportsFamily:MTLGPUFamilyMetal3]) return NULL;
        NSError *error = nil;
        id<MTLLibrary> library = [m->device newLibraryWithSource:@(ot_source) options:nil error:&error];
        if (!library) { NSLog(@"OttoText Metal shader: %@",error); return NULL; }
        MTLFunctionConstantValues *values = [MTLFunctionConstantValues new];
        bool traps = false;
        [values setConstantValue:&traps type:MTLDataTypeBool atIndex:YUGO_TRAPS_CONSTANT];
        MTLRenderPipelineDescriptor *p = [MTLRenderPipelineDescriptor new];
        p.vertexFunction = [library newFunctionWithName:@(atlas_abi_entries[atlas_abi_Main_glyph_vertex].symbol) constantValues:values error:&error];
        p.fragmentFunction = [library newFunctionWithName:@(atlas_abi_entries[atlas_abi_Main_glyph_fragment].symbol) constantValues:values error:&error];
        if (!p.vertexFunction || !p.fragmentFunction) return NULL;
        MTLRenderPipelineColorAttachmentDescriptor *c = p.colorAttachments[0];
        c.pixelFormat = MTLPixelFormatRGBA8Unorm;
        c.blendingEnabled = YES;
        c.sourceRGBBlendFactor = c.sourceAlphaBlendFactor = MTLBlendFactorOne;
        c.destinationRGBBlendFactor = c.destinationAlphaBlendFactor = MTLBlendFactorOneMinusSourceAlpha;
        m->pipeline = [m->device newRenderPipelineStateWithDescriptor:p error:&error];
        p.fragmentFunction = [library newFunctionWithName:@(atlas_abi_entries[atlas_abi_Main_image_fragment].symbol) constantValues:values error:&error];
        if (!p.fragmentFunction) return NULL;
        m->images = [m->device newRenderPipelineStateWithDescriptor:p error:&error];
        m->queue = [m->device newCommandQueue];
        if (!m->pipeline || !m->images || !m->queue) { NSLog(@"OttoText Metal pipeline: %@",error); return NULL; }
        m->pages = [NSMutableArray new]; m->instances = [NSMutableData new]; m->batches = [NSMutableData new];
        return (OTGPU *)(__bridge_retained void *)m;
    }
}
void ot_gpu_close(OTGPU *g) { if (g) CFBridgingRelease(g); }
void ot_gpu_reset(OTGPU *g) {
    OTMetal *m=metal(g);
    [m->pages removeAllObjects]; m->instances.length=0; m->batches.length=0; m->vertices=nil;
}
int32_t ot_gpu_page(OTGPU *g,int32_t w,int32_t h,int32_t color) {
    @autoreleasepool {
        OTMetal *m=metal(g);
        MTLTextureDescriptor *d=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:color ? MTLPixelFormatRGBA8Unorm : MTLPixelFormatR32Float width:w height:h mipmapped:NO];
        d.usage=MTLTextureUsageShaderRead; d.storageMode=MTLStorageModeShared;
        id<MTLTexture> t=[m->device newTextureWithDescriptor:d];
        if (!t) return -1;
        [m->pages addObject:t]; return 0;
    }
}
int32_t ot_gpu_tile(OTGPU *g,int32_t page,int32_t x,int32_t y,int32_t w,int32_t h,const uint8_t *pixels) {
    @autoreleasepool {
        OTMetal *m=metal(g);
        if (page<0 || (NSUInteger)page>=m->pages.count || !pixels || w<=0 || h<=0) return -1;
        id<MTLTexture> t=m->pages[page];
        if (x<0 || y<0 || (NSUInteger)x+w>t.width || (NSUInteger)y+h>t.height) return -1;
        if (t.pixelFormat==MTLPixelFormatRGBA8Unorm) {
            [t replaceRegion:MTLRegionMake2D(x,y,w,h) mipmapLevel:0 withBytes:pixels bytesPerRow:(NSUInteger)w*4];
            return 0;
        }
        NSMutableData *data=[NSMutableData dataWithLength:(NSUInteger)w*h*sizeof(float)];
        float *out=data.mutableBytes;
        for (NSUInteger i=0;i<(NSUInteger)w*h;++i) out[i]=pixels[i]*(1.f/255.f);
        [t replaceRegion:MTLRegionMake2D(x,y,w,h) mipmapLevel:0 withBytes:out bytesPerRow:w*sizeof(float)];
        return 0;
    }
}
int32_t ot_gpu_quad(OTGPU *g,int32_t page,int32_t x,int32_t y,int32_t w,int32_t h,int32_t u,int32_t v,uint32_t rgba) {
    OTMetal *m=metal(g);
    if (page<0 || (NSUInteger)page>=m->pages.count) return -1;
    NSUInteger n=m->instances.length/sizeof(Instance);
    float a=(rgba&255)/255.f;
    Instance i={x,y,w,h,u,v,{0,0},{(rgba>>24)/255.f*a,(rgba>>16&255)/255.f*a,(rgba>>8&255)/255.f*a,a}}; [m->instances appendBytes:&i length:sizeof i];
    NSUInteger count=m->batches.length/sizeof(Batch);
    Batch *list=m->batches.mutableBytes;
    if (count && list[count-1].page==page) list[count-1].count++;
    else { Batch b={page,n,1}; [m->batches appendBytes:&b length:sizeof b]; }
    m->vertices=nil; return 0;
}
int32_t ot_gpu_draw(OTGPU *g,int32_t w,int32_t h,int32_t dx,int32_t dy,uint8_t *out) {
    @autoreleasepool {
        OTMetal *m=metal(g);
        if (w<=0 || h<=0) return -1;
        if (m->target.width!=(NSUInteger)w || m->target.height!=(NSUInteger)h) {
            MTLTextureDescriptor *d=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:w height:h mipmapped:NO];
            d.usage=MTLTextureUsageRenderTarget; d.storageMode=MTLStorageModeShared;
            m->target=[m->device newTextureWithDescriptor:d]; if (!m->target) return -1;
        }
        if (!m->vertices && m->instances.length) {
            m->vertices=[m->device newBufferWithBytes:m->instances.bytes length:m->instances.length options:MTLResourceStorageModeShared];
            if (!m->vertices) return -1;
        }
        MTLRenderPassDescriptor *pass=[MTLRenderPassDescriptor renderPassDescriptor];
        pass.colorAttachments[0].texture=m->target; pass.colorAttachments[0].loadAction=MTLLoadActionClear;
        pass.colorAttachments[0].storeAction=MTLStoreActionStore;
        pass.colorAttachments[0].clearColor=MTLClearColorMake(0,0,0,0);
        id<MTLCommandBuffer> command=[m->queue commandBuffer];
        id<MTLRenderCommandEncoder> encoder=[command renderCommandEncoderWithDescriptor:pass];
        if (!encoder) return -1;
        if (m->vertices) [encoder useResource:m->vertices usage:MTLResourceUsageRead stages:MTLRenderStageVertex];
        const Batch *batches=m->batches.bytes;
        for (NSUInteger i=0;i<m->batches.length/sizeof(Batch);++i) {
            Batch b=batches[i];
            id<MTLTexture> page=m->pages[b.page];
            atlas_abi_Main_glyph_vertex_arguments v={.viewport={{2.f/w,2.f/h,dx,dy}},.instances={m->vertices.gpuAddress+b.first*sizeof(Instance),(int64_t)b.count*3}};
            bool color=page.pixelFormat==MTLPixelFormatRGBA8Unorm;
            atlas_abi_Main_glyph_fragment_arguments f={.mask={page.gpuResourceID._impl,(uint32_t)page.width,(uint32_t)page.height}};
            // Both fragment functions take one texture, so they share this argument layout.
            _Static_assert(sizeof f==sizeof(atlas_abi_Main_image_fragment_arguments),"fragment arguments differ");
            [encoder setRenderPipelineState:color ? m->images : m->pipeline];
            [encoder setVertexBytes:&v length:sizeof v atIndex:YUGO_ARGUMENTS_BUFFER];
            [encoder setFragmentBytes:&f length:sizeof f atIndex:YUGO_ARGUMENTS_BUFFER];
            [encoder useResource:page usage:MTLResourceUsageRead stages:MTLRenderStageFragment];
            [encoder drawPrimitives:MTLPrimitiveTypeTriangleStrip vertexStart:0 vertexCount:4 instanceCount:b.count];
        }
        [encoder endEncoding]; [command commit]; [command waitUntilCompleted];
        if (command.status!=MTLCommandBufferStatusCompleted) return -1;
        if (out) [m->target getBytes:out bytesPerRow:(NSUInteger)w*4 fromRegion:MTLRegionMake2D(0,0,w,h) mipmapLevel:0];
        return 0;
    }
}
