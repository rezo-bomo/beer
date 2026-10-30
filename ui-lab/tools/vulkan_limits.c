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
  printf("{\"gpu\":\"%s\",\"vendor\":%u,\"device\":%u,\"uniform_offset_alignment\":%llu,\"max_image_dimension_2d\":%u}\n",p.deviceName,p.vendorID,p.deviceID,(unsigned long long)p.limits.minUniformBufferOffsetAlignment,p.limits.maxImageDimension2D);
  result=0;break;
 }
 vkDestroyInstance(instance,0);return result;
}
