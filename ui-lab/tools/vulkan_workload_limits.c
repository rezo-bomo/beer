// Read-only hardware capability query. No shader or guest data is read.
#include <vulkan/vulkan.h>
#include <stdio.h>
#include <string.h>
int main(void){
 VkInstance instance;VkApplicationInfo app={.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO,.apiVersion=VK_API_VERSION_1_2};
 VkInstanceCreateInfo info={.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,.pApplicationInfo=&app};
 if(vkCreateInstance(&info,0,&instance)!=VK_SUCCESS)return 1;
 uint32_t count=16;VkPhysicalDevice devices[16];int result=1;
 if(vkEnumeratePhysicalDevices(instance,&count,devices)==VK_SUCCESS)for(uint32_t i=0;i<count;i++){
  VkPhysicalDeviceProperties p;vkGetPhysicalDeviceProperties(devices[i],&p);
  if(!strstr(p.deviceName,"Intel")||p.deviceType==VK_PHYSICAL_DEVICE_TYPE_CPU)continue;
  printf("{\"gpu\":\"%s\",\"max_image_dimension_2d\":%u,\"max_push_constants_bytes\":%u,\"max_per_stage_samplers\":%u,\"formats\":[",p.deviceName,p.limits.maxImageDimension2D,p.limits.maxPushConstantsSize,p.limits.maxPerStageDescriptorSamplers);
  VkFormat formats[]={VK_FORMAT_B8G8R8A8_UNORM,VK_FORMAT_B5G5R5A1_UNORM_PACK16};
  const char *names[]={"BGRA8_UNORM","B5G5R5A1_UNORM_PACK16"};
  for(unsigned j=0;j<2;j++){
   VkFormatProperties f;vkGetPhysicalDeviceFormatProperties(devices[i],formats[j],&f);
   unsigned flags=f.optimalTilingFeatures;
   printf("%s{\"format\":\"%s\",\"sampled\":%s,\"color_attachment\":%s,\"linear_filter\":%s,\"blit_src\":%s,\"blit_dst\":%s}",j?",":"",names[j],flags&VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT?"true":"false",flags&VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BIT?"true":"false",flags&VK_FORMAT_FEATURE_SAMPLED_IMAGE_FILTER_LINEAR_BIT?"true":"false",flags&VK_FORMAT_FEATURE_BLIT_SRC_BIT?"true":"false",flags&VK_FORMAT_FEATURE_BLIT_DST_BIT?"true":"false");
  }
  puts("]}");
  result=0;break;
 }
 vkDestroyInstance(instance,0);return result;
}
