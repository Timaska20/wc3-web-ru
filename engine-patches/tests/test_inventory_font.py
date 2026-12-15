from pathlib import Path
import os
import subprocess
import tempfile
import sys

source = Path(sys.argv[1]).read_text()
start = source.index('static void WriteInventoryTitle(void) {')
end = source.index('\nstatic void WriteInventory(', start)
body = source[start:end]
harness = r'''
#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
typedef const char *cstring_t;
typedef struct { int type; } flags_t;
typedef struct { unsigned char r,g,b,a; } color32_t;
typedef struct { flags_t flags; const char *text; color32_t color; } uiFrame_t;
typedef struct { unsigned font,textalignx,textaligny; } uiLabel_t;
#define FT_STRING 1
#define FONT_JUSTIFYCENTER 2
#define FONT_JUSTIFYMIDDLE 3
#define MAKE(T,...) ((T){__VA_ARGS__})
static const char *skin_font = "Fonts\\BLQ55Web.ttf";
static const char *selected;
static int calls, emitted;
static const char *Theme_String(const char *key, const char *fallback) {
    assert(!strcmp(key,"MasterFont"));
    return skin_font ? skin_font : fallback;
}
static const char *UI_GetString(const char *key) {
    assert(!strcmp(key,"INVENTORY")); return "Инвентарь";
}
static unsigned int FontIndex(const char *name,unsigned int size) {
    assert(size==11); selected=name; calls++; return 23;
}
static struct { unsigned int (*FontIndex)(const char *,unsigned int); } gi = { FontIndex };
static void UI_SetFrameRect(uiFrame_t *f,float x,float y,float w,float h) {
    (void)f; (void)x; (void)y; (void)w; (void)h;
}
static void UI_WriteProxyFrame(uiFrame_t *f,uiLabel_t *l,unsigned long n) {
    assert(n==sizeof(*l)); assert(f->flags.type==FT_STRING);
    assert(!strcmp(f->text,"Инвентарь")); assert(l->font==23); emitted++;
}
''' + body + r'''
int main(void) {
    WriteInventoryTitle();
    assert(calls==1 && emitted==1);
    assert(!strcmp(selected,"Fonts\\BLQ55Web.ttf"));
    skin_font=NULL;
    WriteInventoryTitle();
    assert(calls==2 && emitted==2);
    assert(!strcmp(selected,"Fonts\\FRIZQT__.TTF"));
    puts("PASS inventory title uses theme font and existing fallback");
}
'''
with tempfile.TemporaryDirectory() as d:
    c=Path(d)/'test.c';binary=Path(d)/'test';c.write_text(harness)
    subprocess.run([os.environ.get('CC','cc'),'-std=c99','-Werror','-o',str(binary),str(c)],check=True)
    subprocess.run([str(binary)],check=True)
