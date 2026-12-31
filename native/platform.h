#ifndef OTTO_PLATFORM_H
#define OTTO_PLATFORM_H 1
#include <stdint.h>
typedef struct OTWindow OTWindow;
typedef struct OTGPU OTGPU;
enum { OT_CHANGED=1, OT_QUIT=4, OT_CLICK=8, OT_DRAG=16, OT_LEFT=32, OT_RIGHT=64, OT_FACE=128, OT_PRESET=256, OT_AXES=512, OT_FEATURE=1024, OT_TEXT=2048, OT_UP=4096, OT_DOWN=8192, OT_RESET_TEXT=16384, OT_EXPORT=32768,
    OT_STYLE=65536, OT_FILES=131072, OT_SELECT=262144, OT_EXTEND=524288 };
enum { OT_BOLD=1, OT_ITALIC=2, OT_UNDERLINE=4, OT_STRIKETHROUGH=8,
    /* Underline: 0 solid, 1 double, 2 dotted, 3 dashed, 4 wavy. Position: 1 raised, 2 lowered.
       Emphasis: 0 none, 1 dot, 2 circle, 3 double circle, 4 triangle, 5 sesame. Digits: at most this many stand upright. */
    OT_LINE_SHIFT=4, OT_LINE_MASK=7<<4, OT_POSITION_SHIFT=7, OT_POSITION_MASK=3<<7, OT_EMPHASIS_SHIFT=9, OT_EMPHASIS_MASK=7<<9,
    OT_OPEN=1<<12, OT_DIGITS_SHIFT=13, OT_DIGITS_MASK=7<<13, OT_COMBINE=1<<16, OT_LINE_COLORED=1<<17, OT_EMPHASIS_COLORED=1<<18,
    OT_STYLE_BITS=(1<<19)-1 };
enum { OT_ANGLE, OT_OUTLINE, OT_SHADOW, OT_SHADOW_BLUR, OT_GLOW, OT_PADDING, OT_RADIUS, OT_BLUR,
    OT_ROTATE, OT_PATH_SIZE, OT_IMAGE_HEIGHT, OT_IMAGE_DROP, OT_EFFECT_COUNT };
enum { OT_FILL_COLOR, OT_SECOND_COLOR, OT_OUTLINE_COLOR, OT_SHADOW_COLOR, OT_GLOW_COLOR, OT_BOX_COLOR,
    OT_MIDDLE_COLOR, OT_HIGHLIGHT_COLOR, OT_UNDERLINE_COLOR, OT_EMPHASIS_COLOR, OT_COLOR_COUNT };
OTWindow *ot_open(void);
void ot_add_sample(OTWindow *, const uint8_t *name, int32_t name_length, const uint8_t *text, int32_t text_length);
void ot_summary(OTWindow *, int32_t lines, int32_t glyphs, int32_t missing, int32_t clipped, int32_t metal);
/* What `clipped` means: 1 outside the preview, 2 reached by scrolling. */
void ot_context(OTWindow *, int32_t face, uint32_t script, int32_t rtl, int32_t anchor, int32_t caret);
void ot_preview_error(OTWindow *, const uint8_t *, int32_t length);
/* Justification menu: 0 none, 1 Arabic, 2 full. */
void ot_set_justify(OTWindow *, int32_t);
int32_t ot_justify(OTWindow *);
/* Extra pixels: 0 letters, 1 words, 2 lines, 3 paragraphs, 4 first line, 5 tab stops. */
double ot_spacing(OTWindow *, int32_t which);
int32_t ot_max_lines(OTWindow *);
/* Alignment: 0 natural, 1 left, 2 center, 3 right. */
int32_t ot_alignment(OTWindow *);
/* Paragraph direction: 0 automatic, 1 left to right, 2 right to left. */
int32_t ot_direction(OTWindow *);
/* Take the style buttons that were pressed. Returns which changed, and in `on` those now down. */
int32_t ot_style(OTWindow *, int32_t *on);
void ot_set_style(OTWindow *, int32_t on, uint32_t line, uint32_t emphasis);
/* 0 none, 1 vertical, 2 full. */
int32_t ot_hinting(OTWindow *);
void ot_set_hinting(OTWindow *, int32_t);
/* A BCP 47 tag. Returns its UTF-8 length, or -1 until the user edits it. */
int32_t ot_language(OTWindow *, uint8_t *, int32_t capacity);
void ot_set_language(OTWindow *, const uint8_t *, int32_t length);
/* Take a chosen file. Returns the UTF-8 length of its path, or -1 when none are left.
   Kind: 0 font, 1 installed family instead of a path, 2 hyphenation patterns, 3 image. */
int32_t ot_take_file(OTWindow *, int32_t *kind, uint8_t *, int32_t capacity);
/* Report on the file taken last. The face is the first that a font added. */
void ot_file_result(OTWindow *, int32_t face, int32_t failed);
void ot_insert_object(OTWindow *);
int32_t ot_hyphenate(OTWindow *);
int32_t ot_clip(OTWindow *);
/* A listed tab stop, or a negative number after the last. */
double ot_tab_stop(OTWindow *, int32_t which);
/* Highlight menu: 0 words so far, 1 current word, 2 words appear. */
int32_t ot_highlight_mode(OTWindow *);
/* A path for the text in SVG syntax. Returns its length, or -1 for straight text. */
int32_t ot_path(OTWindow *, uint8_t *, int32_t capacity);
void ot_path_result(OTWindow *, int32_t failed);
int32_t ot_gpu_shaping(OTWindow *);
void ot_set_gpu_shaping(OTWindow *, int32_t);
/* Device pixels per point. */
double ot_scale(OTWindow *);
double ot_scroll(OTWindow *, double limit);
void ot_scroll_to(OTWindow *, double);
/* The selection of the text field, in UTF-8 bytes. */
void ot_selection(OTWindow *, int32_t *start, int32_t *end);
void ot_set_selection(OTWindow *, int32_t start, int32_t end);
/* Share of the words to color, from 0 to 1. */
double ot_highlight(OTWindow *);
/* Line break menu: 0 greedy, 1 optimal, 2 balanced. */
int32_t ot_line_breaks(OTWindow *);
/* Punctuation menu: 0 full, 1 adjacent, 2 edges. */
int32_t ot_punctuation(OTWindow *);
int32_t ot_autospace(OTWindow *);
int32_t ot_ruby(OTWindow *);
/* Fill menu: 0 automatic, 1 one color, 2 gradient, 3 gradient with a middle color. */
int32_t ot_fill(OTWindow *);
/* Box menu: 0 none, 1 whole text, 2 each line. */
int32_t ot_box(OTWindow *);
double ot_effect(OTWindow *, int32_t which);
/* Straight RGBA. */
uint32_t ot_effect_color(OTWindow *, int32_t which);
/* Take the chosen file. Returns its UTF-8 length. Format: 0 PNG, 1 SVG, 2 PDF. */
int32_t ot_export(OTWindow *, int32_t *format, uint8_t *path, int32_t capacity);
/* An empty message reports success. */
void ot_export_result(OTWindow *, const uint8_t *message, int32_t length);
void ot_palettes(OTWindow *, int32_t count);
int32_t ot_palette(OTWindow *);
/* Straight RGBA for the current window appearance. */
uint32_t ot_text_color(OTWindow *);
/* Pop a source edit. Returns the UTF-8 replacement length, -1 when empty. */
int32_t ot_edit(OTWindow *, int32_t *start, int32_t *end, uint8_t *, int32_t capacity);
void ot_set_writing_mode(OTWindow *, int32_t);
int32_t ot_writing_mode(OTWindow *);
void ot_type_face(OTWindow *, const uint8_t *, int32_t);
int32_t ot_preferred_face(OTWindow *);
void ot_type_reset(OTWindow *);
void ot_type_preset(OTWindow *, const uint8_t *, int32_t);
void ot_type_select_preset(OTWindow *, int32_t);
void ot_type_axis(OTWindow *, uint32_t, double, double, double);
void ot_type_feature_list(OTWindow *, uint32_t script, uint32_t language, int32_t count);
void ot_type_feature_item(OTWindow *, uint32_t tag, int32_t required);
int32_t ot_type_face_index(OTWindow *);
int32_t ot_type_preset_index(OTWindow *);
double ot_type_value(OTWindow *, int32_t);
int32_t ot_type_feature(OTWindow *, uint8_t *, int32_t);
void ot_close(OTWindow *);
int32_t ot_poll(OTWindow *);
int32_t ot_input(OTWindow *, uint8_t *, int32_t capacity);
void ot_set_input(OTWindow *, const uint8_t *, int32_t length);
void ot_status(OTWindow *, const uint8_t *, int32_t length);
double ot_width(OTWindow *);
double ot_height(OTWindow *);
double ot_size(OTWindow *);
double ot_pointer_x(OTWindow *);
double ot_pointer_y(OTWindow *);
void ot_rect(OTWindow *, double x,double y,double w,double h,int32_t selection);
void ot_glyphs_clear(OTWindow *);
void ot_glyph(OTWindow *, double x,double y,int32_t glyph,int32_t start,int32_t end);
void ot_show(OTWindow *, const uint8_t *rgba,int32_t w,int32_t h);
OTGPU *ot_gpu_create(void);
void ot_gpu_close(OTGPU *);
void ot_gpu_reset(OTGPU *);
/* Color pages take premultiplied RGBA tiles, other pages take coverage. */
int32_t ot_gpu_page(OTGPU *, int32_t w,int32_t h,int32_t color);
int32_t ot_gpu_tile(OTGPU *, int32_t page,int32_t x,int32_t y,int32_t w,int32_t h,const uint8_t *pixels);
int32_t ot_gpu_quad(OTGPU *, int32_t page,int32_t x,int32_t y,int32_t w,int32_t h,int32_t u,int32_t v,uint32_t rgba);
int32_t ot_gpu_draw(OTGPU *, int32_t w,int32_t h,int32_t dx,int32_t dy,uint8_t *rgba);
#endif
