// Minimal declarations for the Apple Objective-C runtime already in the guest.
// No Apple SDK headers or Foundation implementation are bundled.
#pragma once
#include <stddef.h>
#include <stdint.h>
typedef unsigned long NSUInteger;
typedef long NSInteger;
typedef _Bool BOOL;
#define YES ((_Bool)1)
#define NO ((_Bool)0)
#define nil ((id)0)
#define NS_ENUM(type,name) enum name : type name; enum name : type
#define NS_OPTIONS(type,name) NS_ENUM(type,name)
@protocol NSObject
- (id)retain;
- (oneway void)release;
@end
__attribute__((objc_root_class))
@interface NSObject <NSObject> { Class isa; }
+ (instancetype)alloc;
+ (instancetype)new;
- (instancetype)init;
- (id)retain;
- (oneway void)release;
- (id)copy;
- (id)autorelease;
- (void)dealloc;
@end
@class NSString,NSError;
