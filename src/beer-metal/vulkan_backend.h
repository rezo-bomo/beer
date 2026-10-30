#pragma once
#include <stddef.h>
#include <stdint.h>
typedef struct BeerVK BeerVK;
typedef struct {
    int has_viewport,has_scissor;
    double viewport[6];
    uint32_t scissor[4];
} BeerRasterState;
BeerVK *beer_vk_create(char *error, size_t error_size);
const char *beer_vk_name(BeerVK *vk);
int beer_vk_pipeline(BeerVK *vk,const char *vertex,const char *fragment,char *error,size_t error_size);
int beer_vk_draw(BeerVK *vk,uint32_t width,uint32_t height,const float clear[4],float angle,uint32_t start,uint32_t count,const BeerRasterState *raster,uint8_t **pixels,char *error,size_t error_size);
void beer_vk_destroy(BeerVK *vk);
