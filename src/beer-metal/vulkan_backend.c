// Offscreen Vulkan renderer. SDL presents the returned GPU pixels; it does not draw the triangle.
#include "vulkan_backend.h"
#include <vulkan/vulkan.h>
#include <SDL2/SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct BeerVK {
    VkInstance instance; VkPhysicalDevice physical; VkDevice device; VkQueue queue; uint32_t family;
    VkCommandPool pool; VkCommandBuffer cmd; VkFence fence;
    VkRenderPass renderpass; VkPipelineLayout layout; VkPipeline pipeline;
    VkImage image; VkDeviceMemory image_memory; VkImageView view; VkFramebuffer framebuffer;
    VkBuffer staging; VkDeviceMemory staging_memory; void *mapped;
    uint32_t width,height; char name[VK_MAX_PHYSICAL_DEVICE_NAME_SIZE];
    SDL_Window *window; SDL_Renderer *presenter; SDL_Texture *texture;
    uint32_t presented_width,presented_height;
    uint64_t frame; unsigned validation_errors; VkDebugUtilsMessengerEXT messenger;
};
#define TRY(call) do { VkResult r=(call); if(r!=VK_SUCCESS){snprintf(error,error_size,"%s returned VkResult %d",#call,r);goto fail;} }while(0)
static VKAPI_ATTR VkBool32 VKAPI_CALL debug_callback(VkDebugUtilsMessageSeverityFlagBitsEXT severity,VkDebugUtilsMessageTypeFlagsEXT type,const VkDebugUtilsMessengerCallbackDataEXT *data,void *user) {
    (void)type; BeerVK *v=user;
    if(severity & VK_DEBUG_UTILS_MESSAGE_SEVERITY_ERROR_BIT_EXT) v->validation_errors++;
    fprintf(stderr,"BEER_VULKAN_VALIDATION: %s\n",data->pMessage); return VK_FALSE;
}
static uint32_t memory_type(BeerVK *v,uint32_t bits,VkMemoryPropertyFlags flags) {
    VkPhysicalDeviceMemoryProperties p; vkGetPhysicalDeviceMemoryProperties(v->physical,&p);
    for(uint32_t i=0;i<p.memoryTypeCount;i++) if((bits&(1u<<i)) && (p.memoryTypes[i].propertyFlags&flags)==flags) return i;
    return UINT32_MAX;
}
static void target_free(BeerVK *v) {
    if(v->mapped) vkUnmapMemory(v->device,v->staging_memory);
    if(v->framebuffer) vkDestroyFramebuffer(v->device,v->framebuffer,NULL);
    if(v->view) vkDestroyImageView(v->device,v->view,NULL);
    if(v->image) vkDestroyImage(v->device,v->image,NULL);
    if(v->image_memory) vkFreeMemory(v->device,v->image_memory,NULL);
    if(v->staging) vkDestroyBuffer(v->device,v->staging,NULL);
    if(v->staging_memory) vkFreeMemory(v->device,v->staging_memory,NULL);
    v->framebuffer=VK_NULL_HANDLE;v->view=VK_NULL_HANDLE;v->image=VK_NULL_HANDLE;
    v->image_memory=VK_NULL_HANDLE;v->staging=VK_NULL_HANDLE;v->staging_memory=VK_NULL_HANDLE;v->mapped=NULL;
}
BeerVK *beer_vk_create(char *error,size_t error_size) {
    BeerVK *v=calloc(1,sizeof(*v)); if(!v) return NULL;
    VkApplicationInfo app={.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO,.pApplicationName="Beer Metal to Vulkan",.apiVersion=VK_API_VERSION_1_0};
    const char *layers[]={"VK_LAYER_KHRONOS_validation"},*exts[]={VK_EXT_DEBUG_UTILS_EXTENSION_NAME};
    int validation=getenv("BEER_VK_VALIDATION") && strcmp(getenv("BEER_VK_VALIDATION"),"0");
    VkDebugUtilsMessengerCreateInfoEXT dbg={.sType=VK_STRUCTURE_TYPE_DEBUG_UTILS_MESSENGER_CREATE_INFO_EXT,
        .messageSeverity=VK_DEBUG_UTILS_MESSAGE_SEVERITY_WARNING_BIT_EXT|VK_DEBUG_UTILS_MESSAGE_SEVERITY_ERROR_BIT_EXT,
        .messageType=VK_DEBUG_UTILS_MESSAGE_TYPE_GENERAL_BIT_EXT|VK_DEBUG_UTILS_MESSAGE_TYPE_VALIDATION_BIT_EXT|VK_DEBUG_UTILS_MESSAGE_TYPE_PERFORMANCE_BIT_EXT,
        .pfnUserCallback=debug_callback,.pUserData=v};
    VkInstanceCreateInfo ci={.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,.pApplicationInfo=&app,
        .enabledLayerCount=validation?1:0,.ppEnabledLayerNames=layers,.enabledExtensionCount=validation?1:0,.ppEnabledExtensionNames=exts,.pNext=validation?&dbg:NULL};
    TRY(vkCreateInstance(&ci,NULL,&v->instance));
    if(validation) {
        PFN_vkCreateDebugUtilsMessengerEXT create=(void*)vkGetInstanceProcAddr(v->instance,"vkCreateDebugUtilsMessengerEXT");
        if(!create){snprintf(error,error_size,"Validation messenger unavailable");goto fail;}
        TRY(create(v->instance,&dbg,NULL,&v->messenger));
    }
    uint32_t n=0; TRY(vkEnumeratePhysicalDevices(v->instance,&n,NULL));
    VkPhysicalDevice *devices=calloc(n,sizeof(*devices));
    if(!devices || !n){free(devices);snprintf(error,error_size,"No Vulkan devices");goto fail;}
    VkResult enumeration=vkEnumeratePhysicalDevices(v->instance,&n,devices);
    if(enumeration!=VK_SUCCESS){free(devices);snprintf(error,error_size,"Device enumeration failed");goto fail;}
    const char *wanted=getenv("BEER_GPU"); int best=-1;
    for(uint32_t i=0;i<n;i++) {
        VkPhysicalDeviceProperties p; vkGetPhysicalDeviceProperties(devices[i],&p);
        if(wanted && !strstr(p.deviceName,wanted)) continue;
        if(p.deviceType==VK_PHYSICAL_DEVICE_TYPE_CPU && !getenv("BEER_ALLOW_SOFTWARE")) continue;
        uint32_t qn=0;vkGetPhysicalDeviceQueueFamilyProperties(devices[i],&qn,NULL);
        VkQueueFamilyProperties *qs=calloc(qn,sizeof(*qs)); if(!qs) continue;
        vkGetPhysicalDeviceQueueFamilyProperties(devices[i],&qn,qs);
        for(uint32_t q=0;q<qn;q++) if(qs[q].queueFlags&VK_QUEUE_GRAPHICS_BIT) {
            // Prefer integrated graphics for a laptop, unless explicitly selected.
            int score=p.deviceType==VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU?3:p.deviceType==VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU?2:0;
            if(score>best){best=score;v->physical=devices[i];v->family=q;snprintf(v->name,sizeof(v->name),"%s",p.deviceName);}
            break;
        }
        free(qs);
    }
    free(devices);
    if(!v->physical){snprintf(error,error_size,"No matching hardware Vulkan GPU (BEER_GPU=%s)",wanted?wanted:"auto");goto fail;}
    float priority=1;
    VkDeviceQueueCreateInfo qi={.sType=VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,.queueFamilyIndex=v->family,.queueCount=1,.pQueuePriorities=&priority};
    VkDeviceCreateInfo di={.sType=VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,.queueCreateInfoCount=1,.pQueueCreateInfos=&qi};
    TRY(vkCreateDevice(v->physical,&di,NULL,&v->device)); vkGetDeviceQueue(v->device,v->family,0,&v->queue);
    VkCommandPoolCreateInfo pi={.sType=VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,.queueFamilyIndex=v->family,.flags=VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT};
    TRY(vkCreateCommandPool(v->device,&pi,NULL,&v->pool));
    VkCommandBufferAllocateInfo ai={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,.commandPool=v->pool,.level=VK_COMMAND_BUFFER_LEVEL_PRIMARY,.commandBufferCount=1};
    TRY(vkAllocateCommandBuffers(v->device,&ai,&v->cmd));
    VkFenceCreateInfo fi={.sType=VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};TRY(vkCreateFence(v->device,&fi,NULL,&v->fence));
    VkAttachmentDescription color={.format=VK_FORMAT_R8G8B8A8_UNORM,.samples=VK_SAMPLE_COUNT_1_BIT,.loadOp=VK_ATTACHMENT_LOAD_OP_CLEAR,.storeOp=VK_ATTACHMENT_STORE_OP_STORE,
        .stencilLoadOp=VK_ATTACHMENT_LOAD_OP_DONT_CARE,.stencilStoreOp=VK_ATTACHMENT_STORE_OP_DONT_CARE,.initialLayout=VK_IMAGE_LAYOUT_UNDEFINED,.finalLayout=VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL};
    VkAttachmentReference ref={.attachment=0,.layout=VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
    VkSubpassDescription sub={.pipelineBindPoint=VK_PIPELINE_BIND_POINT_GRAPHICS,.colorAttachmentCount=1,.pColorAttachments=&ref};
    VkSubpassDependency deps[]={
        {.srcSubpass=VK_SUBPASS_EXTERNAL,.dstSubpass=0,.srcStageMask=VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,.dstStageMask=VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,.dstAccessMask=VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT},
        {.srcSubpass=0,.dstSubpass=VK_SUBPASS_EXTERNAL,.srcStageMask=VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,.dstStageMask=VK_PIPELINE_STAGE_TRANSFER_BIT,.srcAccessMask=VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT,.dstAccessMask=VK_ACCESS_TRANSFER_READ_BIT}};
    VkRenderPassCreateInfo ri={.sType=VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,.attachmentCount=1,.pAttachments=&color,.subpassCount=1,.pSubpasses=&sub,.dependencyCount=2,.pDependencies=deps};
    TRY(vkCreateRenderPass(v->device,&ri,NULL,&v->renderpass));
    VkPushConstantRange range={.stageFlags=VK_SHADER_STAGE_VERTEX_BIT,.offset=0,.size=sizeof(float)};
    VkPipelineLayoutCreateInfo li={.sType=VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,.pushConstantRangeCount=1,.pPushConstantRanges=&range};
    TRY(vkCreatePipelineLayout(v->device,&li,NULL,&v->layout));
    VkPhysicalDeviceProperties p;vkGetPhysicalDeviceProperties(v->physical,&p);
    fprintf(stderr,"BEER_VULKAN_DEVICE name=\"%s\" vendor=0x%04x device=0x%04x type=%u validation=%d\n",v->name,p.vendorID,p.deviceID,p.deviceType,validation);
    return v;
fail: beer_vk_destroy(v); return NULL;
}
const char *beer_vk_name(BeerVK *v){return v->name;}
static VkShaderModule shader(BeerVK *v,const char *path) {
    FILE *f=fopen(path,"rb");if(!f)return VK_NULL_HANDLE;
    fseek(f,0,SEEK_END);long size=ftell(f);rewind(f);
    if(size<20 || size%4){fclose(f);return VK_NULL_HANDLE;}
    uint32_t *data=malloc((size_t)size);if(!data){fclose(f);return VK_NULL_HANDLE;}
    if(fread(data,1,size,f)!=(size_t)size){free(data);fclose(f);return VK_NULL_HANDLE;}fclose(f);
    VkShaderModuleCreateInfo ci={.sType=VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,.codeSize=(size_t)size,.pCode=data};
    VkShaderModule module=VK_NULL_HANDLE;vkCreateShaderModule(v->device,&ci,NULL,&module);free(data);return module;
}
int beer_vk_pipeline(BeerVK *v,const char *vertex,const char *fragment,char *error,size_t error_size) {
    VkShaderModule vs=shader(v,vertex),fs=shader(v,fragment);
    if(!vs || !fs){snprintf(error,error_size,"Invalid SPIR-V modules");goto fail;}
    VkPipelineShaderStageCreateInfo stages[]={
        {.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,.stage=VK_SHADER_STAGE_VERTEX_BIT,.module=vs,.pName="main"},
        {.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,.stage=VK_SHADER_STAGE_FRAGMENT_BIT,.module=fs,.pName="main"}};
    VkPipelineVertexInputStateCreateInfo vertex_input={.sType=VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
    VkPipelineInputAssemblyStateCreateInfo assembly={.sType=VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,.topology=VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
    VkPipelineViewportStateCreateInfo viewport={.sType=VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO,.viewportCount=1,.scissorCount=1};
    VkPipelineRasterizationStateCreateInfo raster={.sType=VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,.polygonMode=VK_POLYGON_MODE_FILL,.cullMode=VK_CULL_MODE_NONE,.frontFace=VK_FRONT_FACE_COUNTER_CLOCKWISE,.lineWidth=1};
    VkPipelineMultisampleStateCreateInfo multi={.sType=VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,.rasterizationSamples=VK_SAMPLE_COUNT_1_BIT};
    VkPipelineColorBlendAttachmentState attachment={.colorWriteMask=VK_COLOR_COMPONENT_R_BIT|VK_COLOR_COMPONENT_G_BIT|VK_COLOR_COMPONENT_B_BIT|VK_COLOR_COMPONENT_A_BIT};
    VkPipelineColorBlendStateCreateInfo blend={.sType=VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,.attachmentCount=1,.pAttachments=&attachment};
    VkDynamicState dynamic[]={VK_DYNAMIC_STATE_VIEWPORT,VK_DYNAMIC_STATE_SCISSOR};
    VkPipelineDynamicStateCreateInfo ds={.sType=VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO,.dynamicStateCount=2,.pDynamicStates=dynamic};
    VkGraphicsPipelineCreateInfo ci={.sType=VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,.stageCount=2,.pStages=stages,.pVertexInputState=&vertex_input,.pInputAssemblyState=&assembly,
        .pViewportState=&viewport,.pRasterizationState=&raster,.pMultisampleState=&multi,.pColorBlendState=&blend,.pDynamicState=&ds,.layout=v->layout,.renderPass=v->renderpass};
    VkPipeline pipeline=VK_NULL_HANDLE;
    TRY(vkCreateGraphicsPipelines(v->device,VK_NULL_HANDLE,1,&ci,NULL,&pipeline));
    if(v->pipeline) vkDestroyPipeline(v->device,v->pipeline,NULL);v->pipeline=pipeline;
    vkDestroyShaderModule(v->device,vs,NULL);vkDestroyShaderModule(v->device,fs,NULL);return 1;
fail:
    if(vs)vkDestroyShaderModule(v->device,vs,NULL);if(fs)vkDestroyShaderModule(v->device,fs,NULL);return 0;
}
static int target(BeerVK *v,uint32_t width,uint32_t height,char *error,size_t error_size) {
    if(width==v->width && height==v->height && v->mapped)return 1;
    target_free(v);
    VkImageCreateInfo ii={.sType=VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,.imageType=VK_IMAGE_TYPE_2D,.format=VK_FORMAT_R8G8B8A8_UNORM,.extent={width,height,1},
        .mipLevels=1,.arrayLayers=1,.samples=VK_SAMPLE_COUNT_1_BIT,.tiling=VK_IMAGE_TILING_OPTIMAL,.usage=VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT};
    TRY(vkCreateImage(v->device,&ii,NULL,&v->image));VkMemoryRequirements mr;vkGetImageMemoryRequirements(v->device,v->image,&mr);
    uint32_t mt=memory_type(v,mr.memoryTypeBits,VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
    if(mt==UINT32_MAX){snprintf(error,error_size,"No image memory type");goto fail;}
    VkMemoryAllocateInfo ma={.sType=VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,.allocationSize=mr.size,.memoryTypeIndex=mt};
    TRY(vkAllocateMemory(v->device,&ma,NULL,&v->image_memory));TRY(vkBindImageMemory(v->device,v->image,v->image_memory,0));
    VkImageViewCreateInfo vi={.sType=VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,.image=v->image,.viewType=VK_IMAGE_VIEW_TYPE_2D,.format=VK_FORMAT_R8G8B8A8_UNORM,.subresourceRange={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1}};
    TRY(vkCreateImageView(v->device,&vi,NULL,&v->view));
    VkFramebufferCreateInfo fi={.sType=VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO,.renderPass=v->renderpass,.attachmentCount=1,.pAttachments=&v->view,.width=width,.height=height,.layers=1};
    TRY(vkCreateFramebuffer(v->device,&fi,NULL,&v->framebuffer));
    VkBufferCreateInfo bi={.sType=VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,.size=(VkDeviceSize)width*height*4,.usage=VK_BUFFER_USAGE_TRANSFER_DST_BIT};
    TRY(vkCreateBuffer(v->device,&bi,NULL,&v->staging));vkGetBufferMemoryRequirements(v->device,v->staging,&mr);
    mt=memory_type(v,mr.memoryTypeBits,VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    if(mt==UINT32_MAX){snprintf(error,error_size,"No coherent staging memory");goto fail;}
    ma.allocationSize=mr.size;ma.memoryTypeIndex=mt;
    TRY(vkAllocateMemory(v->device,&ma,NULL,&v->staging_memory));TRY(vkBindBufferMemory(v->device,v->staging,v->staging_memory,0));
    TRY(vkMapMemory(v->device,v->staging_memory,0,VK_WHOLE_SIZE,0,&v->mapped));
    v->width=width;v->height=height;return 1;
fail:target_free(v);return 0;
}
static int present(BeerVK *v,char *error,size_t error_size) {
    if(!getenv("BEER_WINDOW"))return 1;
    if(!v->window) {
        if(SDL_InitSubSystem(SDL_INIT_VIDEO)){snprintf(error,error_size,"SDL: %s",SDL_GetError());return 0;}
        char title[512];snprintf(title,sizeof(title),"Beer | Metal -> Vulkan | %s | S: screenshot, Esc: close",v->name);
        v->window=SDL_CreateWindow(title,SDL_WINDOWPOS_CENTERED,SDL_WINDOWPOS_CENTERED,768,768,SDL_WINDOW_RESIZABLE);
        if(v->window)v->presenter=SDL_CreateRenderer(v->window,-1,SDL_RENDERER_SOFTWARE);
        if(!v->presenter){snprintf(error,error_size,"SDL presenter: %s",SDL_GetError());return 0;}
    }
    if(!v->texture || v->presented_width!=v->width || v->presented_height!=v->height) {
        if(v->texture)SDL_DestroyTexture(v->texture);
        v->texture=SDL_CreateTexture(v->presenter,SDL_PIXELFORMAT_RGBA32,SDL_TEXTUREACCESS_STREAMING,v->width,v->height);
        if(!v->texture){snprintf(error,error_size,"SDL texture: %s",SDL_GetError());return 0;}
        v->presented_width=v->width;v->presented_height=v->height;
    }
    SDL_Event event;
    while(SDL_PollEvent(&event)) {
        if(event.type==SDL_QUIT || (event.type==SDL_KEYDOWN && event.key.keysym.sym==SDLK_ESCAPE)) {SDL_Quit();exit(0);}
        if(event.type==SDL_KEYDOWN && event.key.keysym.sym==SDLK_s) {
            const char *dir=getenv("BEER_CAPTURE_DIR");char file[4096];
            snprintf(file,sizeof(file),"%s/screenshot-%06llu.bmp",dir?dir:".",(unsigned long long)v->frame);
            SDL_Surface *s=SDL_CreateRGBSurfaceWithFormatFrom(v->mapped,v->width,v->height,32,v->width*4,SDL_PIXELFORMAT_RGBA32);
            if(s){if(SDL_SaveBMP(s,file)==0)fprintf(stderr,"BEER_SCREENSHOT %s\n",file);SDL_FreeSurface(s);}
        }
    }
    SDL_UpdateTexture(v->texture,NULL,v->mapped,v->width*4);
    SDL_SetRenderDrawColor(v->presenter,6,8,10,255);SDL_RenderClear(v->presenter);
    SDL_RenderSetLogicalSize(v->presenter,v->width,v->height);SDL_RenderCopy(v->presenter,v->texture,NULL,NULL);SDL_RenderPresent(v->presenter);
    return 1;
}
int beer_vk_draw(BeerVK *v,uint32_t width,uint32_t height,const float clear[4],float angle,uint32_t start,uint32_t count,const BeerRasterState *raster,uint8_t **pixels,char *error,size_t error_size) {
    if(!v->pipeline || !width || !height || width>8192 || height>8192){snprintf(error,error_size,"Invalid pipeline or texture dimensions");return 0;}
    if(!target(v,width,height,error,error_size))return 0;
    TRY(vkResetCommandBuffer(v->cmd,0));
    VkCommandBufferBeginInfo begin={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,.flags=VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};TRY(vkBeginCommandBuffer(v->cmd,&begin));
    VkClearValue cv;memcpy(cv.color.float32,clear,sizeof(float)*4);
    VkRenderPassBeginInfo ri={.sType=VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,.renderPass=v->renderpass,.framebuffer=v->framebuffer,.renderArea={{0,0},{width,height}},.clearValueCount=1,.pClearValues=&cv};
    vkCmdBeginRenderPass(v->cmd,&ri,VK_SUBPASS_CONTENTS_INLINE);vkCmdBindPipeline(v->cmd,VK_PIPELINE_BIND_POINT_GRAPHICS,v->pipeline);
    VkViewport viewport={.x=0,.y=0,.width=width,.height=height,.minDepth=0,.maxDepth=1};VkRect2D scissor={{0,0},{width,height}};
    if(raster && raster->has_viewport) {
        viewport=(VkViewport){.x=raster->viewport[0],.y=raster->viewport[1],.width=raster->viewport[2],.height=raster->viewport[3],.minDepth=raster->viewport[4],.maxDepth=raster->viewport[5]};
    }
    if(raster && raster->has_scissor) scissor=(VkRect2D){{(int32_t)raster->scissor[0],(int32_t)raster->scissor[1]},{raster->scissor[2],raster->scissor[3]}};
    vkCmdSetViewport(v->cmd,0,1,&viewport);vkCmdSetScissor(v->cmd,0,1,&scissor);
    vkCmdPushConstants(v->cmd,v->layout,VK_SHADER_STAGE_VERTEX_BIT,0,sizeof(angle),&angle);vkCmdDraw(v->cmd,count,1,start,0);vkCmdEndRenderPass(v->cmd);
    VkBufferImageCopy copy={.imageSubresource={VK_IMAGE_ASPECT_COLOR_BIT,0,0,1},.imageExtent={width,height,1}};
    vkCmdCopyImageToBuffer(v->cmd,v->image,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,v->staging,1,&copy);
    VkBufferMemoryBarrier barrier={.sType=VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER,.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT,.dstAccessMask=VK_ACCESS_HOST_READ_BIT,.srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,.buffer=v->staging,.size=VK_WHOLE_SIZE};
    vkCmdPipelineBarrier(v->cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,0,NULL,1,&barrier,0,NULL);
    TRY(vkEndCommandBuffer(v->cmd));TRY(vkResetFences(v->device,1,&v->fence));
    VkSubmitInfo submit={.sType=VK_STRUCTURE_TYPE_SUBMIT_INFO,.commandBufferCount=1,.pCommandBuffers=&v->cmd};
    TRY(vkQueueSubmit(v->queue,1,&submit,v->fence));TRY(vkWaitForFences(v->device,1,&v->fence,VK_TRUE,10000000000ULL));
    if(v->validation_errors){snprintf(error,error_size,"Vulkan validation reported %u errors",v->validation_errors);return 0;}
    if(!present(v,error,error_size))return 0;
    *pixels=v->mapped;v->frame++;return 1;
fail:return 0;
}
void beer_vk_destroy(BeerVK *v) {
    if(!v)return;
    if(v->device){vkDeviceWaitIdle(v->device);target_free(v);
        if(v->pipeline)vkDestroyPipeline(v->device,v->pipeline,NULL);if(v->layout)vkDestroyPipelineLayout(v->device,v->layout,NULL);
        if(v->renderpass)vkDestroyRenderPass(v->device,v->renderpass,NULL);if(v->fence)vkDestroyFence(v->device,v->fence,NULL);
        if(v->pool)vkDestroyCommandPool(v->device,v->pool,NULL);vkDestroyDevice(v->device,NULL);}
    if(v->messenger){PFN_vkDestroyDebugUtilsMessengerEXT destroy=(void*)vkGetInstanceProcAddr(v->instance,"vkDestroyDebugUtilsMessengerEXT");if(destroy)destroy(v->instance,v->messenger,NULL);}
    if(v->instance)vkDestroyInstance(v->instance,NULL);
    if(v->texture)SDL_DestroyTexture(v->texture);if(v->presenter)SDL_DestroyRenderer(v->presenter);if(v->window)SDL_DestroyWindow(v->window);
    free(v);
}
