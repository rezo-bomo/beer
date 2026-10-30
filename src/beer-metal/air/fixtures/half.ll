; Authored Beer AIR fixture. No Apple binary or extracted shader body.
; Semantics mirror the owned Metal triangle fixture: vertex_id selects positions
; and colors, buffer(0) supplies rotation, and the fragment returns its varying.
source_filename = "beer-owned-air"
target datalayout = "e-p:64:64:64-i64:64-v16:16-v24:32-v32:32-v48:64-v64:64-v96:128-v128:128-n8:16:32"
target triple = "air64-apple-ios14.0.0"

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
  %ha = fptrunc float 0x3FF0013AA0000000 to half
  %sum = fadd half %ha, 0xH0CEA
  %wide = fpext half %sum to float
  %delta = fsub float %wide, 1.0
  %red = fmul float %delta, 1000.0
  %hv = fptrunc <2 x float> <float 0x3FF0013AA0000000, float 0x3FD5555540000000> to <2 x half>
  %vs = fadd <2 x half> %hv, <half 0xH0CEA, half 0xH3555>
  %wv = fpext <2 x half> %vs to <2 x float>
  %green = extractelement <2 x float> %wv, i32 1
  %hp = fmul half 0xH3555, 0xH3555
  %hd = fdiv half %hp, 0xH4000
  %blue = fpext half %hd to float
  %o0 = insertelement <4 x float> poison, float %red, i32 0
  %o1 = insertelement <4 x float> %o0, float %green, i32 1
  %o2 = insertelement <4 x float> %o1, float %blue, i32 2
  %o3 = insertelement <4 x float> %o2, float 1.0, i32 3
  ret <4 x float> %o3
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
!14 = !{i32 0, !"air.fragment_input", !"user(beer_color)", !"air.center", !"air.perspective", !"air.arg_type_name", !"float4", !"air.arg_name", !"varying"}
!20 = !{i32 2, i32 3, i32 0}
!21 = !{!"Metal", i32 2, i32 3, i32 0}
