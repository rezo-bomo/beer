; Authored Beer AIR fixture. No Apple binary or extracted shader body.
; Semantics mirror the owned Metal triangle fixture: vertex_id selects positions
; and colors, buffer(0) supplies rotation, and the fragment returns its varying.
source_filename = "beer-owned-air"
target datalayout = "e-p:64:64:64-i64:64-v16:16-v24:32-v32:32-v48:64-v64:64-v96:128-v128:128-n8:16:32"
target triple = "air64-apple-ios14.0.0"


; Original Beer function-constant/initializer fixture. Presence is distinct from zero.
@beer_mode = internal addrspace(2) externally_initialized constant i8 undef, align 1
@beer_optional = internal addrspace(2) externally_initialized constant i8 undef, align 1
@beer_predicate = internal addrspace(2) global i8 0, align 1
@beer_interface_predicate = internal addrspace(2) global i8 0, align 1
@llvm.global_ctors = appending global [1 x { i32, ptr, ptr }] [{ i32, ptr, ptr } { i32 65535, ptr @beer_initialize, ptr null }]
declare i1 @air.is_function_constant_defined(ptr addrspace(2))
define internal void @beer_initialize() section "air.static_init" {
entry:
  %mode = load i8, ptr addrspace(2) @beer_mode, align 1
  %present = call i1 @air.is_function_constant_defined(ptr addrspace(2) @beer_optional)
  br i1 %present, label %provided, label %absent
provided:
  %enabled = icmp ne i8 %mode, 0
  %byte = zext i1 %enabled to i8
  br label %done
absent:
  br label %done
done:
  %chosen = phi i8 [ %byte, %provided ], [ 0, %absent ]
  store i8 %chosen, ptr addrspace(2) @beer_predicate, align 1
  %inverse = xor i8 %chosen, 1
  store i8 %inverse, ptr addrspace(2) @beer_interface_predicate, align 1
  ret void
}

declare float @air.sin.f32(float)
declare float @air.cos.f32(float)

define <{<4 x float>, <4 x float>}> @beer_vertex(i32 %vid, ptr addrspace(2) %constant) {
entry:
  %a = load float, ptr addrspace(2) %constant, align 4
  %cs = call float @air.cos.f32(float %a)
  %sn = call float @air.sin.f32(float %a)
  %zero = icmp eq i32 %vid, 0
  %one = icmp eq i32 %vid, 1
  %right = select i1 %one, float 0x3FE4CCCCC0000000, float 0.0
  %x = select i1 %zero, float 0xBFE4CCCCC0000000, float %right
  %bottom = select i1 %one, float -0.5, float 0x3FE6666660000000
  %y = select i1 %zero, float -0.5, float %bottom
  %xx = fmul float %cs, %x
  %xy = fmul float %sn, %y
  %px = fsub float %xx, %xy
  %yx = fmul float %sn, %x
  %yy = fmul float %cs, %y
  %py = fadd float %yx, %yy
  %p0 = insertelement <4 x float> poison, float %px, i32 0
  %p1 = insertelement <4 x float> %p0, float %py, i32 1
  %p2 = insertelement <4 x float> %p1, float 0.0, i32 2
  %p3 = insertelement <4 x float> %p2, float 1.0, i32 3
  %other_color = select i1 %one, <4 x float> <float 0.0, float 1.0, float 0.0, float 1.0>, <4 x float> <float 0.0, float 0.0, float 1.0, float 1.0>
  %color = select i1 %zero, <4 x float> <float 1.0, float 0.0, float 0.0, float 1.0>, <4 x float> %other_color
  %out0 = insertvalue <{<4 x float>, <4 x float>}> poison, <4 x float> %p3, 0
  %out1 = insertvalue <{<4 x float>, <4 x float>}> %out0, <4 x float> %color, 1
  ret <{<4 x float>, <4 x float>}> %out1
}

define <4 x float> @beer_fragment(<4 x float> %varying) {
entry:
  %flag = load i8, ptr addrspace(2) @beer_predicate, align 1
  %active = icmp ne i8 %flag, 0
  %selected = select i1 %active, <4 x float> <float 1.0, float 0.0, float 1.0, float 1.0>, <4 x float> %varying
  ret <4 x float> %selected
}

!air.vertex = !{!0}
!air.fragment = !{!10}
!air.version = !{!20}
!air.language_version = !{!21}
!0 = !{ptr @beer_vertex, !1, !4}
!1 = !{!2, !3}
!2 = !{!"air.position", !"air.arg_type_name", !"float4", !"air.arg_name", !"position"}
!3 = !{!"air.vertex_output", !"user(beer_color)", !"air.arg_type_name", !"float4", !"air.arg_name", !"color"}
!4 = !{!5, !6}
!5 = !{i32 0, !"air.vertex_id", !"air.arg_type_name", !"uint", !"air.arg_name", !"vid"}
!6 = !{i32 1, !"air.buffer", !"air.buffer_size", i32 4, !"air.location_index", i32 0, i32 1, !"air.read", !"air.address_space", i32 2, !"air.arg_type_size", i32 4, !"air.arg_type_align_size", i32 4, !"air.arg_type_name", !"float", !"air.arg_name", !"angle"}
!10 = !{ptr @beer_fragment, !11, !13}
!11 = !{!12}
!12 = !{!"air.render_target", i32 0, i32 0, !"air.arg_type_name", !"float4"}
!13 = !{!14}
!14 = !{i32 0, !"air.function_constant", !32, !"air.fragment_input", !"user(beer_color)", !"air.center", !"air.perspective", !"air.arg_type_name", !"float4", !"air.arg_name", !"varying"}
!20 = !{i32 2, i32 3, i32 0}
!21 = !{!"Metal", i32 2, i32 3, i32 0}

!air.function_constants = !{!30, !31}
!30 = !{ptr addrspace(2) @beer_mode, !"bool", !"beer_mode", i32 7, i1 true}
!31 = !{ptr addrspace(2) @beer_optional, !"uchar", !"beer_optional", i32 8, i1 false}
!32 = !{ptr addrspace(2) @beer_interface_predicate, !"bool", !"beer_varying_enabled"}
