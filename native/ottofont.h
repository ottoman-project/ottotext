#ifndef OTTO_FONT_WINDOW_H
#define OTTO_FONT_WINDOW_H 1
#include <stdint.h>
/* String lengths count UTF-8 bytes. */
typedef struct OFWindow OFWindow;
/* The same order as EventKind in ottofont/src/editor.yugo. The last four only come from the window. */
enum { OF_NONE, OF_DOWN, OF_DRAG, OF_UP, OF_HOVER, OF_SCROLL, OF_ZOOM, OF_ARROW, OF_COMMAND, OF_FIELD, OF_SPACE,
    OF_RESIZE, OF_FILE, OF_CLOSE, OF_AXIS };
enum { OF_SHIFT=1, OF_OPTION=2, OF_CONTROL=4, OF_APPLE=8 };
/* The same order as Field. */
enum { OF_NAME, OF_CODES, OF_WIDTH, OF_LEFT, OF_RIGHT, OF_X, OF_Y, OF_SEARCH, OF_SAMPLE, OF_PART, OF_KERN, OF_FIRST_GROUP, OF_SECOND_GROUP,
    OF_STROKE, OF_OFFSET, OF_CORNERS, OF_SLANT, OF_LAYER, OF_FIELD_COUNT };
/* Without a window, only the picture functions and of_snapshot work. */
OFWindow *of_open(int32_t visible);
void of_close(OFWindow *);
/* An empty title adds a separator. A zero key leaves the item without a shortcut. */
void of_menu(OFWindow *, const uint8_t *menu, int32_t menu_length, const uint8_t *title, int32_t length,
    uint32_t key, int32_t modifiers, int32_t command);
void of_tool(OFWindow *, const uint8_t *symbol, int32_t symbol_length, const uint8_t *title, int32_t length, int32_t command);
void of_show(OFWindow *);
/* After of_wait, drain events with of_next until it returns 0. */
void of_wait(OFWindow *, double seconds);
int32_t of_next(OFWindow *, int32_t *kind, int32_t *code, int32_t *clicks, int32_t *modifiers, double *x, double *y, double *dx, double *dy);
/* The text or path of the event taken last. Returns the length, or -1 if there is no room. */
int32_t of_event_text(OFWindow *, uint8_t *, int32_t capacity);
double of_width(OFWindow *);
double of_height(OFWindow *);
void of_begin(OFWindow *);
void of_step(OFWindow *, int32_t kind, double x, double y, double a, double b, double c, double d, int32_t tint);
void of_label(OFWindow *, const uint8_t *, int32_t length);
void of_end(OFWindow *);
void of_set_field(OFWindow *, int32_t field, const uint8_t *, int32_t length, int32_t enabled);
void of_message(OFWindow *, const uint8_t *, int32_t length);
void of_title(OFWindow *, const uint8_t *, int32_t length, int32_t edited);
/* OF_AXIS carries the axis index in code and the new value in x. */
void of_axis_count(OFWindow *, int32_t count);
void of_axis(OFWindow *, int32_t which, const uint8_t *name, int32_t length, double low, double value, double high);
void of_select_tool(OFWindow *, int32_t which);
/* Ask for a file. Returns the length of its path, or -1 if nothing was chosen.
   Kind: 0 open a font, 1 save as UFO, 2 save as TTF, 3 save as OTF, 4 save as SVG, 5 open an SVG file, 6 open a picture. */
int32_t of_ask_file(OFWindow *, int32_t kind, const uint8_t *name, int32_t name_length, uint8_t *, int32_t capacity);
/* Ask with up to three buttons. Returns the number of the one pressed. Empty titles are left out. */
int32_t of_ask(OFWindow *, const uint8_t *title, int32_t title_length, const uint8_t *detail, int32_t detail_length,
    const uint8_t *first, int32_t first_length, const uint8_t *second, int32_t second_length, const uint8_t *third, int32_t third_length);
/* Apply returns 1 and makes the text available through of_edited_length and of_edited. Cancel returns 0. */
int32_t of_edit_text(OFWindow *, const uint8_t *title, int32_t title_length, const uint8_t *detail, int32_t detail_length,
    const uint8_t *text, int32_t length);
int32_t of_edited_length(OFWindow *);
int32_t of_edited(OFWindow *, uint8_t *, int32_t capacity);
/* Read a picture file as gray pixels on white, made smaller if a side is longer than most. The pixels need width times
   height bytes. Returns 0, or -1 if it cannot be read. With no room for pixels, it only gives the size. */
int32_t of_read_picture(const uint8_t *path, int32_t length, int32_t most, int32_t *width, int32_t *height, uint8_t *gray, int32_t capacity);
int32_t of_image_size(const uint8_t *path, int32_t length, int32_t *width, int32_t *height);
/* Write a picture file again as a PNG file, the right way up, and made smaller if a side is longer than most. Returns 0, or -1. */
int32_t of_convert_image(const uint8_t *from, int32_t from_length, const uint8_t *to, int32_t to_length, int32_t most);
/* Draw the picture into a PNG file at two pixels per point. Returns 0, or -1 on failure. */
int32_t of_snapshot(OFWindow *, const uint8_t *path, int32_t length, double width, double height, int32_t dark);
#endif
