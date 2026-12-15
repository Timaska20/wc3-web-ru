import fs from 'node:fs';
import path from 'node:path';

const inputDir = process.argv[2];
if (!inputDir) throw new Error('usage: node test-addalpha.mjs /path/to/open-realm');
const { chromium } = await import(process.env.PLAYWRIGHT_CORE_MODULE || 'playwright-core');

// Use the production descriptor's GLSL, with optional fog code omitted.
const input = fs.readFileSync(path.join(inputDir, 'renderer/r_shader.c'), 'utf8');
const desc = input.slice(input.indexOf('const shader_desc_t sd_model ='));
const text = desc.slice(desc.indexOf('.FragmentBody ='), desc.indexOf('\n};'));
const glsl = [...text.matchAll(/^\s*("(?:[^"\\]|\\.)*")/gm)].map(m => JSON.parse(m[1])).join('');
if (!glsl.includes('if (u_layerAlphaOnly) col.a *= u_layerAlpha;')) throw new Error('production shader not found');

const options = {headless: true, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']};
if (process.env.CHROMIUM_EXECUTABLE) options.executablePath = process.env.CHROMIUM_EXECUTABLE;
if (process.env.CHROMIUM_NO_SANDBOX === '1') options.args.push('--no-sandbox');
const browser = await chromium.launch(options);
const page = await browser.newPage();
const result = await page.evaluate(fragment => {
  const c=document.createElement('canvas'); c.width=c.height=1;
  const gl=c.getContext('webgl2', {antialias:false,preserveDrawingBuffer:true});
  if (!gl) throw Error('WebGL2 unavailable');
  function compile(type, source) { const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s; }
  const vertex=`#version 300 es
  in vec2 a_position; out vec2 v_texcoord; out vec4 v_color; out vec3 v_lighting;
  void main(){ gl_Position=vec4(a_position,0.,1.);v_texcoord=vec2(.5);v_color=vec4(1.);v_lighting=vec3(1.); }`;
  const prefix=`#version 300 es
  precision highp float; in vec2 v_texcoord; in vec4 v_color; in vec3 v_lighting;
  uniform sampler2D u_texture; uniform vec4 u_geosetColor; uniform mat3 u_uvMatrix;
  uniform float u_layerAlpha; uniform bool u_layerAlphaOnly; uniform bool u_unshaded;
  uniform bool u_alphaKey; uniform float u_alphaCutoff; out vec4 outColor;\n`;
  const program=gl.createProgram();gl.attachShader(program,compile(gl.VERTEX_SHADER,vertex));gl.attachShader(program,compile(gl.FRAGMENT_SHADER,prefix+fragment+'\nvoid main(){outColor=frag();}'));gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));gl.useProgram(program);
  const buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);const loc=gl.getAttribLocation(program,'a_position');gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,2,gl.FLOAT,false,0,0);
  const tex=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,tex);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([128,128,128,128]));gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST);
  const u=n=>gl.getUniformLocation(program,n);gl.uniform1i(u('u_texture'),0);gl.uniform1i(u('u_unshaded'),1);gl.uniform1i(u('u_alphaKey'),0);gl.uniform4f(u('u_geosetColor'),1,1,1,1);gl.uniformMatrix3fv(u('u_uvMatrix'),false,new Float32Array([1,0,0,0,1,0,0,0,1]));
  gl.enable(gl.BLEND);gl.blendFunc(gl.SRC_ALPHA,gl.ONE);gl.viewport(0,0,1,1);let actual=[];
  for(const alpha of [.13,.45,1]) for(const only of [false,true]) {gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT);gl.uniform1f(u('u_layerAlpha'),alpha);gl.uniform1i(u('u_layerAlphaOnly'),only?1:0);gl.drawArrays(gl.TRIANGLES,0,3);let p=new Uint8Array(4);gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p);actual.push({alpha,only,red:p[0]});}
  return actual;
},glsl);
await browser.close();
for (const v of result) { const factor=(128/255)**2; const expected=255*factor*(v.only?v.alpha:v.alpha*v.alpha);if(Math.abs(v.red-expected)>2)throw Error(`${JSON.stringify(v)} expected ~${expected}`); }
console.log(JSON.stringify(result));console.log('PASS production model fragment: AddAlpha single weight; other path unchanged');
