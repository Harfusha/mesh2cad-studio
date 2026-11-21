Shader "Scan2CAD/PointCloud"
{
    Properties
    {
        _Color ("Point Color", Color) = (0.1, 0.85, 1.0, 0.92)
        _PointSize ("Point Size (pixels)", Range(1, 9)) = 4
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "RenderType"="Transparent" }
        Blend SrcAlpha OneMinusSrcAlpha
        ZWrite Off
        ZTest LEqual
        Cull Off

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            fixed4 _Color;
            float _PointSize;

            struct appdata
            {
                float4 vertex : POSITION;
                float4 color : COLOR;
            };

            struct v2f
            {
                float4 position : SV_POSITION;
                float4 color : COLOR;
                float pointSize : PSIZE;
            };

            v2f vert (appdata v)
            {
                v2f o;
                o.position = UnityObjectToClipPos(v.vertex);
                // When vertex color is default zero/unassigned, fallback to _Color
                float hasColor = max(max(v.color.r, v.color.g), v.color.b);
                o.color = hasColor > 0.01 ? v.color : _Color;
                o.pointSize = _PointSize;
                return o;
            }

            fixed4 frag (v2f i) : SV_Target
            {
                return i.color;
            }
            ENDCG
        }
    }
    FallBack Off
}
