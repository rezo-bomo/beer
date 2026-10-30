; Original Beer half-varying interpolation test. A full-screen triangle supplies
; a ramp. The fragment magnifies any failure to round the interpolated half input.
source_filename = "beer-half-varying"
target triple = "air64-apple-ios14.0.0"
define <{<4 x float>, <4 x half>}> @beer_vertex(i32 %vid) {
entry:
  %one = icmp eq i32 %vid, 1
  %two = icmp eq i32 %vid, 2
  %x = select i1 %one, float 3.0, float -1.0
  %y = select i1 %two, float 3.0, float -1.0
  %p0 = insertelement <4 x float> poison, float %x, i32 0
  %p1 = insertelement <4 x float> %p0, float %y, i32 1
  %p2 = insertelement <4 x float> %p1, float 0.0, i32 2
  %p3 = insertelement <4 x float> %p2, float 1.0, i32 3
  %color = select i1 %one, <4 x half> <half 0xH3C00, half 0xH0000, half 0xH0000, half 0xH3C00>, <4 x half> <half 0xH0000, half 0xH0000, half 0xH0000, half 0xH3C00>
  %o0 = insertvalue <{<4 x float>, <4 x half>}> poison, <4 x float> %p3, 0
  %o1 = insertvalue <{<4 x float>, <4 x half>}> %o0, <4 x half> %color, 1
  ret <{<4 x float>, <4 x half>}> %o1
}
define <4 x float> @beer_fragment(<4 x half> %varying) {
entry:
  %v = extractelement <4 x half> %varying, i32 0
  %wide = fpext half %v to float
  %delta = fsub float %wide, 0x3FD0080000000000
  %red = fmul float %delta, 100000.0
  %o0 = insertelement <4 x float> poison, float %red, i32 0
  %o1 = insertelement <4 x float> %o0, float 0.0, i32 1
  %o2 = insertelement <4 x float> %o1, float 0.0, i32 2
  %o3 = insertelement <4 x float> %o2, float 1.0, i32 3
  ret <4 x float> %o3
}
!air.vertex = !{!0}
!air.fragment = !{!10}
!air.version = !{!20}
!air.language_version = !{!21}
!0 = !{ptr @beer_vertex, !1, !4}
!1 = !{!2, !3}
!2 = !{!"air.position", !"air.arg_type_name", !"float4"}
!3 = !{!"air.vertex_output", !"user(half_color)", !"air.arg_type_name", !"half4"}
!4 = !{!5}
!5 = !{i32 0, !"air.vertex_id", !"air.arg_type_name", !"uint"}
!10 = !{ptr @beer_fragment, !11, !13}
!11 = !{!12}
!12 = !{!"air.render_target", i32 0, i32 0, !"air.arg_type_name", !"float4"}
!13 = !{!14}
!14 = !{i32 0, !"air.fragment_input", !"user(half_color)", !"air.center", !"air.perspective", !"air.arg_type_name", !"half4"}
!20 = !{i32 2, i32 3, i32 0}
!21 = !{!"Metal", i32 2, i32 3, i32 0}
