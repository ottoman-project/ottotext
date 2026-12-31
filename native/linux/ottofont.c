#include <math.h>
#include "../ottofont.h"
#include "gtk_common.h"

/* The same order as StepKind and Tint in ottofont/src/scene.yugo. */
enum { STEP_MOVE, STEP_LINE, STEP_CURVE, STEP_CLOSE, STEP_FILL, STEP_STROKE, STEP_CLIP, STEP_UNCLIP, STEP_TEXT, STEP_IMAGE };
typedef struct { int32_t kind, tint, label; double v[6]; } OFStep;
typedef struct { int32_t kind, code, clicks, modifiers; double x, y, dx, dy; char *text; } OFEvent;
typedef struct { char *title; guint key; GdkModifierType modifiers; int32_t command; } OFItem;
typedef struct { char *name; GMenu *menu, *section; } OFMenu;
typedef struct { GtkWidget *row, *name, *slider, *value; } OFAxis;
struct OFWindow {
    GtkWidget *window, *bar, *canvas, *tools, *axes, *message, *fields[OF_FIELD_COUNT];
    gboolean edited[OF_FIELD_COUNT];
    GtkWidget *focus;
    guint leaving;
    /* Ignore change signals from programmatic updates. */
    gboolean setting;
    GQueue events;
    char *taken;
    GArray *steps;
    GPtrArray *labels, *menus, *items, *buttons;
    GArray *sliders;
    GMenu *model;
    GSimpleActionGroup *actions;
    char *image_path;
    cairo_surface_t *image;
    gboolean down, space;
    int32_t clicks;
    guint32 press_time;
    double press_x, press_y, last_x, last_y, pinch;
    char *folder, *edited_text;
};

static int32_t give(const char *text, uint8_t *bytes, int32_t capacity) {
    gsize length = strlen(text);
    if (capacity < 0 || length > (gsize)capacity) return -1;
    if (length) memcpy(bytes, text, length);
    return (int32_t)length;
}
static OFEvent *add(OFWindow *w, int32_t kind) {
    OFEvent *e = g_new0(OFEvent, 1);
    e->kind = kind;
    e->clicks = 1;
    g_queue_push_tail(&w->events, e);
    return e;
}
static void event_free(gpointer data) { g_free(((OFEvent *)data)->text); g_free(data); }

static cairo_surface_t *surface_of(GdkPixbuf *picture) {
    int wide = gdk_pixbuf_get_width(picture), high = gdk_pixbuf_get_height(picture);
    int channels = gdk_pixbuf_get_n_channels(picture), stride = gdk_pixbuf_get_rowstride(picture);
    cairo_surface_t *surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, wide, high);
    if (cairo_surface_status(surface) != CAIRO_STATUS_SUCCESS) { cairo_surface_destroy(surface); return NULL; }
    const guint8 *from = gdk_pixbuf_read_pixels(picture);
    guint8 *to = cairo_image_surface_get_data(surface);
    int step = cairo_image_surface_get_stride(surface);
    for (int y = 0; y < high; ++y) {
        const guint8 *in = from + (gsize)y * (gsize)stride;
        guint32 *out = (guint32 *)(void *)(to + (gsize)y * (gsize)step);
        for (int x = 0; x < wide; ++x, in += channels) {
            guint32 alpha = channels == 4 ? in[3] : 255;
            out[x] = alpha << 24 | (in[0] * alpha + 127) / 255 << 16 | (in[1] * alpha + 127) / 255 << 8 | (in[2] * alpha + 127) / 255;
        }
    }
    cairo_surface_mark_dirty(surface);
    return surface;
}
static GdkPixbuf *read_picture(const uint8_t *path, int32_t length) {
    char *name = string(path, length);
    GdkPixbuf *picture = *name ? gdk_pixbuf_new_from_file(name, NULL) : NULL;
    g_free(name);
    return picture;
}
static GdkPixbuf *upright(const uint8_t *path, int32_t length, int32_t most) {
    GdkPixbuf *raw = most > 0 ? read_picture(path, length) : NULL;
    if (!raw) return NULL;
    GdkPixbuf *picture = gdk_pixbuf_apply_embedded_orientation(raw);
    g_object_unref(raw);
    if (!picture) return NULL;
    int wide = gdk_pixbuf_get_width(picture), high = gdk_pixbuf_get_height(picture), longest = MAX(wide, high);
    if (longest <= most) return picture;
    double scale = (double)most / longest;
    GdkPixbuf *smaller = gdk_pixbuf_scale_simple(picture, MAX(1, (int)lround(wide * scale)), MAX(1, (int)lround(high * scale)), GDK_INTERP_BILINEAR);
    g_object_unref(picture);
    return smaller;
}
static cairo_surface_t *image_at(OFWindow *w, const char *path) {
    if (g_strcmp0(path, w->image_path)) {
        g_free(w->image_path);
        w->image_path = g_strdup(path);
        g_clear_pointer(&w->image, cairo_surface_destroy);
        GdkPixbuf *picture = read_picture((const uint8_t *)path, (int32_t)strlen(path));
        if (picture) { w->image = surface_of(picture); g_object_unref(picture); }
    }
    return w->image;
}
int32_t of_read_picture(const uint8_t *path, int32_t length, int32_t most, int32_t *width, int32_t *height, uint8_t *gray, int32_t capacity) {
    GdkPixbuf *picture = upright(path, length, most);
    if (!picture) return -1;
    int wide = gdk_pixbuf_get_width(picture), high = gdk_pixbuf_get_height(picture);
    int channels = gdk_pixbuf_get_n_channels(picture), stride = gdk_pixbuf_get_rowstride(picture);
    int32_t result = -1;
    *width = wide;
    *height = high;
    if (!gray) result = 0;
    else if ((gint64)capacity >= (gint64)wide * high) {
        /* Weight the channels in linear light. */
        float light[256];
        for (int i = 0; i < 256; ++i) { double v = i / 255.0; light[i] = (float)(v <= 0.04045 ? v / 12.92 : pow((v + 0.055) / 1.055, 2.4)); }
        guint8 stored[4097];
        for (int i = 0; i <= 4096; ++i) stored[i] = (guint8)lround(255 * pow(i / 4096.0, 1 / 2.2));
        const guint8 *from = gdk_pixbuf_read_pixels(picture);
        for (int y = 0; y < high; ++y) {
            const guint8 *in = from + (gsize)y * (gsize)stride;
            for (int x = 0; x < wide; ++x, in += channels) {
                /* Bypass the lookup table for gray pixels to preserve dark shades that quantize to the same entry. */
                int shade = in[0] == in[1] && in[1] == in[2] ? in[0]
                    : stored[(int)lroundf(4096 * (0.2126f * light[in[0]] + 0.7152f * light[in[1]] + 0.0722f * light[in[2]]))];
                int alpha = channels == 4 ? in[3] : 255;
                gray[(gsize)y * (gsize)wide + (gsize)x] = (guint8)((shade * alpha + 255 * (255 - alpha) + 127) / 255);
            }
        }
        result = 0;
    }
    g_object_unref(picture);
    return result;
}
int32_t of_image_size(const uint8_t *path, int32_t length, int32_t *width, int32_t *height) {
    GdkPixbuf *picture = read_picture(path, length);
    if (!picture) return -1;
    *width = gdk_pixbuf_get_width(picture);
    *height = gdk_pixbuf_get_height(picture);
    g_object_unref(picture);
    return 0;
}
int32_t of_convert_image(const uint8_t *from, int32_t from_length, const uint8_t *to, int32_t to_length, int32_t most) {
    GdkPixbuf *picture = upright(from, from_length, most);
    if (!picture) return -1;
    char *name = string(to, to_length);
    gboolean done = *name && gdk_pixbuf_save(picture, name, "png", NULL, NULL);
    g_free(name);
    g_object_unref(picture);
    return done ? 0 : -1;
}

static void use_tint(cairo_t *c, int32_t which, gboolean dark) {
    /* Red, green, blue and percent, for light and for dark windows. */
    static const guint8 colors[][2][4] = {
        {{255, 255, 255, 100}, {30, 30, 30, 100}}, {{0, 0, 0, 5}, {255, 255, 255, 5}}, {{0, 0, 0, 100}, {255, 255, 255, 100}},
        {{0, 0, 0, 12}, {255, 255, 255, 12}}, {{0, 0, 0, 55}, {255, 255, 255, 60}}, {{0, 0, 0, 12}, {255, 255, 255, 14}},
        {{0, 122, 255, 100}, {10, 132, 255, 100}}, {{142, 142, 147, 100}, {152, 152, 157, 100}}, {{48, 176, 199, 100}, {64, 200, 224, 100}},
        {{175, 82, 222, 100}, {191, 90, 242, 100}}, {{255, 149, 0, 100}, {255, 159, 10, 100}}, {{255, 59, 48, 100}, {255, 69, 58, 100}},
        {{0, 122, 255, 28}, {10, 132, 255, 28}},
    };
    const guint8 *v = colors[which >= 0 && which < (int32_t)G_N_ELEMENTS(colors) ? which : 11][dark ? 1 : 0];
    cairo_set_source_rgba(c, v[0] / 255.0, v[1] / 255.0, v[2] / 255.0, v[3] / 100.0);
}
static void draw_text(cairo_t *c, const char *text, const double *v) {
    PangoLayout *layout = pango_cairo_create_layout(c);
    PangoFontDescription *font = pango_font_description_from_string("system-ui, sans-serif");
    pango_font_description_set_absolute_size(font, CLAMP(v[2], 0.1, 2000) * PANGO_SCALE);
    pango_layout_set_font_description(layout, font);
    pango_layout_set_single_paragraph_mode(layout, TRUE);
    pango_layout_set_text(layout, text, -1);
    int width;
    pango_layout_get_size(layout, &width, NULL);
    cairo_move_to(c, v[3] > 0 ? v[0] - (double)width / PANGO_SCALE / 2 : v[0], v[1] - (double)pango_layout_get_baseline(layout) / PANGO_SCALE);
    pango_cairo_show_layout(c, layout);
    cairo_new_path(c);
    pango_font_description_free(font);
    g_object_unref(layout);
}
static void paint(OFWindow *w, cairo_t *c, gboolean dark) {
    use_tint(c, 0, dark);
    cairo_paint(c);
    cairo_save(c);
    cairo_new_path(c);
    for (guint i = 0; i < w->steps->len; ++i) {
        const OFStep *s = &g_array_index(w->steps, OFStep, i);
        const double *v = s->v;
        const char *label = s->label >= 0 ? g_ptr_array_index(w->labels, s->label) : NULL;
        switch (s->kind) {
            case STEP_MOVE: cairo_move_to(c, v[0], v[1]); break;
            case STEP_LINE: if (cairo_has_current_point(c)) cairo_line_to(c, v[0], v[1]); break;
            case STEP_CURVE: if (cairo_has_current_point(c)) cairo_curve_to(c, v[0], v[1], v[2], v[3], v[4], v[5]); break;
            case STEP_CLOSE: if (cairo_has_current_point(c)) cairo_close_path(c); break;
            case STEP_FILL:
                if (s->tint == 13) cairo_set_source_rgba(c, v[0], v[1], v[2], v[3]); else use_tint(c, s->tint, dark);
                cairo_fill(c);
                break;
            case STEP_STROKE: use_tint(c, s->tint, dark); cairo_set_line_width(c, v[2]); cairo_stroke(c); break;
            case STEP_CLIP: cairo_reset_clip(c); cairo_clip(c); break;
            case STEP_UNCLIP: cairo_restore(c); cairo_save(c); cairo_new_path(c); break;
            case STEP_TEXT: if (label) { use_tint(c, s->tint, dark); draw_text(c, label, v); } break;
            case STEP_IMAGE: {
                cairo_surface_t *image = label ? image_at(w, label) : NULL;
                cairo_matrix_t place = {v[2], v[3], v[4], v[5], v[0], v[1]};
                /* A matrix that cannot be undone would stop all drawing. */
                if (!image || fabs(place.xx * place.yy - place.xy * place.yx) < 1e-9) break;
                cairo_save(c);
                cairo_transform(c, &place);
                cairo_translate(c, 0, cairo_image_surface_get_height(image));
                cairo_scale(c, 1, -1);
                cairo_set_source_surface(c, image, 0, 0);
                cairo_paint_with_alpha(c, 0.4);
                cairo_restore(c);
                cairo_new_path(c);
            }
        }
    }
    cairo_restore(c);
}
static void draw_canvas(GtkDrawingArea *area, cairo_t *c, int width, int height, gpointer data) {
    (void)width; (void)height;
    paint(data, c, is_dark(GTK_WIDGET(area)));
}
int32_t of_snapshot(OFWindow *w, const uint8_t *path, int32_t length, double width, double height, int32_t dark) {
    if (!(width >= 1 && height >= 1 && width <= 8192 && height <= 8192)) return -1;
    cairo_surface_t *surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, (int)width * 2, (int)height * 2);
    cairo_t *c = cairo_create(surface);
    cairo_scale(c, 2, 2);
    paint(w, c, dark != 0);
    char *name = string(path, length);
    gboolean good = cairo_status(c) == CAIRO_STATUS_SUCCESS && cairo_surface_write_to_png(surface, name) == CAIRO_STATUS_SUCCESS;
    g_free(name);
    cairo_destroy(c);
    cairo_surface_destroy(surface);
    return good ? 0 : -1;
}

static int field_of(OFWindow *w, GtkWidget *part) {
    for (int i = 0; part && i < OF_FIELD_COUNT; ++i) if (part == w->fields[i] || gtk_widget_is_ancestor(part, w->fields[i])) return i;
    return -1;
}
static void submit(OFWindow *w, int which) {
    w->edited[which] = FALSE;
    OFEvent *e = add(w, OF_FIELD);
    e->code = which;
    e->text = g_strdup(gtk_editable_get_text(GTK_EDITABLE(w->fields[which])));
}
static void release_space(OFWindow *w) { w->space = FALSE; add(w, OF_SPACE); }
/* A field is complete when the keyboard goes elsewhere. Menus take the keyboard only for a moment. */
static void focus_moved(OFWindow *w, GtkWidget *to) {
    if (!to || to == w->focus || is_in_menus(to, w->bar)) return;
    GtkWidget *from = w->focus;
    g_set_weak_pointer(&w->focus, to);
    int field = field_of(w, from);
    if (field >= 0 && field != field_of(w, to) && w->edited[field]) submit(w, field);
    if (from == w->canvas) release_space(w);
}
static void on_focus(GtkWindow *window, GParamSpec *spec, gpointer data) { (void)spec; focus_moved(data, gtk_window_get_focus(window)); }
static void on_active(GtkWindow *window, GParamSpec *spec, gpointer data) {
    (void)spec;
    OFWindow *w = data;
    if (!gtk_window_is_active(window) && w->space) release_space(w);
}
static void focus_canvas(OFWindow *w) { gtk_widget_grab_focus(w->canvas); focus_moved(w, w->canvas); }
static void perform(OFWindow *w, const OFItem *item) {
    static const char *const edits[][2] = {{"Cut", "clipboard.cut"}, {"Copy", "clipboard.copy"}, {"Paste", "clipboard.paste"},
        {"Select All", "selection.select-all"}, {"Undo", "text.undo"}, {"Redo", "text.redo"}};
    if (w->focus && w->focus != w->canvas) {
        for (guint i = 0; i < G_N_ELEMENTS(edits); ++i)
            if (!strcmp(item->title, edits[i][0]) && gtk_widget_activate_action(w->focus, edits[i][1], NULL)) return;
        focus_canvas(w);
    }
    add(w, OF_COMMAND)->code = item->command;
}
static void on_action(GSimpleAction *action, GVariant *which, gpointer data) {
    (void)action;
    OFWindow *w = data;
    guint i = (guint)g_variant_get_int32(which);
    if (i < w->items->len) perform(w, g_ptr_array_index(w->items, i));
}
static void on_quit(GSimpleAction *action, GVariant *none, gpointer data) { (void)action; (void)none; add(data, OF_CLOSE); }
static gboolean leave_menus(gpointer data) {
    OFWindow *w = data;
    w->leaving = 0;
    if (has_open_menu(w->bar)) return G_SOURCE_REMOVE;
    if (w->focus) focus_again(w->focus); else focus_canvas(w);
    return G_SOURCE_REMOVE;
}
static void on_menu_closed(GtkPopover *menu, gpointer data) { (void)menu; OFWindow *w = data; if (!w->leaving) w->leaving = g_idle_add(leave_menus, w); }
static int32_t modifiers(GdkModifierType s) {
    return (s & GDK_SHIFT_MASK ? OF_SHIFT : 0) | (s & GDK_ALT_MASK ? OF_OPTION : 0) | (s & GDK_CONTROL_MASK ? OF_APPLE : 0);
}
static gboolean stands_for(guint pressed, guint key) {
    switch (key) {
        case GDK_KEY_BackSpace: return pressed == GDK_KEY_Delete || pressed == GDK_KEY_KP_Delete;
        case GDK_KEY_Return: return pressed == GDK_KEY_KP_Enter;
        case GDK_KEY_equal: return pressed == GDK_KEY_plus || pressed == GDK_KEY_KP_Add;
        case GDK_KEY_minus: return pressed == GDK_KEY_KP_Subtract;
        case GDK_KEY_0: return pressed == GDK_KEY_KP_0;
        default: return FALSE;
    }
}
static const OFItem *item_for(OFWindow *w, GdkEvent *event, guint pressed, GdkModifierType state, gboolean plain) {
    const OFItem *other = NULL;
    state &= held_keys;
    for (guint i = 0; i < w->items->len; ++i) {
        const OFItem *item = g_ptr_array_index(w->items, i);
        if (!item->key || plain != !item->modifiers) continue;
        GdkModifierType held = plain ? state : item->modifiers;
        if (gdk_keyval_to_lower(pressed) == item->key && state == held) return item;
        if (stands_for(pressed, item->key) && (state & ~GDK_SHIFT_MASK) == (held & ~GDK_SHIFT_MASK)) return item;
        if (!other && is_key(event, pressed, state, item->key, held)) other = item;
    }
    return other;
}
static gboolean on_window_key(GtkEventControllerKey *keys, guint pressed, guint code, GdkModifierType state, gpointer data) {
    (void)code;
    OFWindow *w = data;
    if (!(state & GDK_CONTROL_MASK)) return FALSE;
    if ((state & held_keys) == GDK_CONTROL_MASK && gdk_keyval_to_lower(pressed) == GDK_KEY_q) { add(w, OF_CLOSE); return TRUE; }
    const OFItem *item = item_for(w, gtk_event_controller_get_current_event(GTK_EVENT_CONTROLLER(keys)), pressed, state, FALSE);
    if (!item) return FALSE;
    perform(w, item);
    return TRUE;
}
/* Menu keys without Control only work here, so that they can still be typed into fields. */
static gboolean on_canvas_key(GtkEventControllerKey *keys, guint pressed, guint code, GdkModifierType state, gpointer data) {
    (void)code;
    OFWindow *w = data;
    int32_t arrow = pressed == GDK_KEY_Left || pressed == GDK_KEY_KP_Left ? 0 : pressed == GDK_KEY_Right || pressed == GDK_KEY_KP_Right ? 1
        : pressed == GDK_KEY_Down || pressed == GDK_KEY_KP_Down ? 2 : pressed == GDK_KEY_Up || pressed == GDK_KEY_KP_Up ? 3 : -1;
    if (arrow >= 0) {
        OFEvent *e = add(w, OF_ARROW);
        e->code = arrow;
        e->modifiers = modifiers(state);
        return TRUE;
    }
    if (pressed == GDK_KEY_space) {
        if (!w->space) { w->space = TRUE; add(w, OF_SPACE)->code = 1; }
        return TRUE;
    }
    if (state & (GDK_CONTROL_MASK | GDK_SUPER_MASK)) return FALSE;
    const OFItem *item = item_for(w, gtk_event_controller_get_current_event(GTK_EVENT_CONTROLLER(keys)), pressed, state, TRUE);
    if (!item) return FALSE;
    add(w, OF_COMMAND)->code = item->command;
    return TRUE;
}
static void on_canvas_key_up(GtkEventControllerKey *keys, guint released, guint code, GdkModifierType state, gpointer data) {
    (void)keys; (void)code; (void)state;
    OFWindow *w = data;
    if (released == GDK_KEY_space && w->space) release_space(w);
}

static OFEvent *mouse(OFWindow *w, int32_t kind, GdkEvent *event, double x, double y) {
    OFEvent *e = add(w, kind);
    e->modifiers = modifiers(gdk_event_get_modifier_state(event));
    double left = 0, top = 0;
    GtkNative *native = gtk_widget_get_native(w->canvas);
    gtk_native_get_surface_transform(native, &left, &top);
    graphene_point_t from = GRAPHENE_POINT_INIT((float)(x - left), (float)(y - top)), to;
    if (gtk_widget_compute_point(GTK_WIDGET(native), w->canvas, &from, &to)) { e->x = to.x; e->y = to.y; }
    if (kind == OF_DOWN || kind == OF_UP) e->clicks = w->clicks;
    return e;
}
static void press(OFWindow *w, GdkEvent *event, double x, double y) {
    int within = 400, near = 5;
    g_object_get(gtk_widget_get_settings(w->canvas), "gtk-double-click-time", &within, "gtk-double-click-distance", &near, NULL);
    guint32 now = gdk_event_get_time(event);
    gboolean again = w->clicks > 0 && now - w->press_time <= (guint32)within && fabs(x - w->press_x) <= near && fabs(y - w->press_y) <= near;
    w->clicks = again ? w->clicks + 1 : 1;
    w->press_time = now;
    w->press_x = x;
    w->press_y = y;
    w->down = TRUE;
    focus_canvas(w);
    mouse(w, OF_DOWN, event, x, y);
}
static void release(OFWindow *w, GdkEvent *event, double x, double y) {
    if (!w->down) return;
    w->down = FALSE;
    mouse(w, OF_UP, event, x, y);
}
static void drag(OFWindow *w, GdkEvent *event, double x, double y) {
    /* GTK coalesces motion events, so replay the intermediate coordinates before the final position. */
    guint count = 0;
    GdkTimeCoord *before = gdk_event_get_history(event, &count);
    for (guint i = 0; i < count; ++i)
        if (before[i].flags & GDK_AXIS_FLAG_X) mouse(w, OF_DRAG, event, before[i].axes[GDK_AXIS_X], before[i].axes[GDK_AXIS_Y]);
    g_free(before);
    mouse(w, OF_DRAG, event, x, y);
}
static void scroll(OFWindow *w, GdkEvent *event, double x, double y) {
    double dx = 0, dy = 0;
    switch (gdk_scroll_event_get_direction(event)) {
        case GDK_SCROLL_UP: dy = -1; break;
        case GDK_SCROLL_DOWN: dy = 1; break;
        case GDK_SCROLL_LEFT: dx = -1; break;
        case GDK_SCROLL_RIGHT: dx = 1; break;
        case GDK_SCROLL_SMOOTH: gdk_scroll_event_get_deltas(event, &dx, &dy); break;
    }
    if (dx == 0 && dy == 0) return;
    if (gdk_scroll_event_get_unit(event) == GDK_SCROLL_UNIT_WHEEL) {
        if (dx == 0 && gdk_event_get_modifier_state(event) & GDK_SHIFT_MASK) { dx = dy; dy = 0; }
        dx *= 48;
        dy *= 48;
    }
    OFEvent *e = mouse(w, OF_SCROLL, event, x, y);
    e->dx = -dx;
    e->dy = -dy;
}
static gboolean on_pointer(GtkEventControllerLegacy *controller, GdkEvent *event, gpointer data) {
    (void)controller;
    OFWindow *w = data;
    double x = 0, y = 0;
    GdkEventType type = gdk_event_get_event_type(event);
    /* Scrolling has no place of its own, so it happens where the pointer was last. */
    if (gdk_event_get_position(event, &x, &y)) { w->last_x = x; w->last_y = y; }
    else if (type == GDK_SCROLL) { x = w->last_x; y = w->last_y; }
    else return FALSE;
    switch (type) {
        case GDK_BUTTON_PRESS:
            if (gdk_button_event_get_button(event) != GDK_BUTTON_PRIMARY) return FALSE;
            press(w, event, x, y);
            return TRUE;
        case GDK_BUTTON_RELEASE:
            if (gdk_button_event_get_button(event) != GDK_BUTTON_PRIMARY) return FALSE;
            release(w, event, x, y);
            return TRUE;
        case GDK_MOTION_NOTIFY:
            /* The desktop can take the pointer away during a drag, and then no release arrives. */
            if (w->down && !(gdk_event_get_modifier_state(event) & GDK_BUTTON1_MASK)) release(w, event, x, y);
            if (w->down) drag(w, event, x, y);
            else if (!(gdk_event_get_modifier_state(event) & (GDK_BUTTON2_MASK | GDK_BUTTON3_MASK))) mouse(w, OF_HOVER, event, x, y);
            return FALSE;
        case GDK_TOUCH_BEGIN: case GDK_TOUCH_UPDATE: case GDK_TOUCH_END: case GDK_TOUCH_CANCEL:
            if (!gdk_touch_event_get_emulating_pointer(event)) return FALSE;
            if (type == GDK_TOUCH_BEGIN) press(w, event, x, y);
            else if (type != GDK_TOUCH_UPDATE) release(w, event, x, y);
            else if (w->down) drag(w, event, x, y);
            return TRUE;
        case GDK_SCROLL: scroll(w, event, x, y); return TRUE;
        case GDK_TOUCHPAD_PINCH: {
            double scale = gdk_touchpad_event_get_pinch_scale(event);
            GdkTouchpadGesturePhase phase = gdk_touchpad_event_get_gesture_phase(event);
            if (phase == GDK_TOUCHPAD_GESTURE_PHASE_BEGIN) w->pinch = 1;
            else if (phase == GDK_TOUCHPAD_GESTURE_PHASE_UPDATE && scale > 0 && w->pinch > 0) {
                mouse(w, OF_ZOOM, event, x, y)->dx = scale / w->pinch;
                w->pinch = scale;
            }
            return TRUE;
        }
        default: return FALSE;
    }
}
static void on_resize(GtkDrawingArea *area, int width, int height, gpointer data) { (void)area; (void)width; (void)height; add(data, OF_RESIZE); }
static gboolean on_drop(GtkDropTarget *target, const GValue *value, double x, double y, gpointer data) {
    (void)target; (void)x; (void)y;
    GSList *files = g_value_get_boxed(value);
    char *path = files ? g_file_get_path(files->data) : NULL;
    if (path) add(data, OF_FILE)->text = path;
    return path != NULL;
}

/* The search and the sample text act at once, the others when they are complete. */
static void on_changed(GtkEditable *field, gpointer data) {
    OFWindow *w = data;
    int which = field_of(w, GTK_WIDGET(field));
    if (w->setting || which < 0) return;
    if (which == OF_SEARCH || which == OF_SAMPLE) submit(w, which); else w->edited[which] = TRUE;
}
static gboolean on_field_key(GtkEventControllerKey *keys, guint pressed, guint code, GdkModifierType state, gpointer data) {
    (void)code;
    OFWindow *w = data;
    int which = field_of(w, gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(keys)));
    if (which < 0 || state & held_keys) return FALSE;
    if (pressed == GDK_KEY_Return || pressed == GDK_KEY_KP_Enter) {
        if (w->edited[which]) submit(w, which);
        focus_canvas(w);
        return TRUE;
    }
    if (pressed != GDK_KEY_Escape) return FALSE;
    /* The next redraw restores the original field value. */
    w->edited[which] = FALSE;
    focus_canvas(w);
    add(w, OF_RESIZE);
    return TRUE;
}
static void on_tool(GtkButton *button, gpointer data) {
    focus_canvas(data);
    add(data, OF_COMMAND)->code = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(button), "command"));
}
static void on_slide(GtkRange *slider, gpointer data) {
    OFWindow *w = data;
    if (w->setting) return;
    OFEvent *e = add(w, OF_AXIS);
    e->code = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(slider), "axis"));
    e->x = gtk_range_get_value(slider);
}
static gboolean on_close(GtkWindow *window, gpointer data) { (void)window; add(data, OF_CLOSE); return TRUE; }

static GtkWidget *caption(const char *text, int width) {
    GtkWidget *label = gtk_label_new(text);
    gtk_label_set_xalign(GTK_LABEL(label), 0);
    gtk_widget_add_css_class(label, "of-caption");
    gtk_widget_set_size_request(label, width, -1);
    return label;
}
static void add_heading(GtkWidget *side, const char *text) {
    GtkWidget *label = gtk_label_new(text);
    gtk_label_set_xalign(GTK_LABEL(label), 0);
    gtk_widget_add_css_class(label, "heading");
    gtk_widget_set_margin_top(label, 9);
    gtk_box_append(GTK_BOX(side), label);
}
static void add_row(OFWindow *w, GtkWidget *side, int one, const char *first, int two, const char *second) {
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    gtk_box_append(GTK_BOX(row), caption(first, two < 0 ? 62 : 48));
    gtk_box_append(GTK_BOX(row), w->fields[one]);
    name_control(w->fields[one], first);
    if (two >= 0) {
        gtk_box_append(GTK_BOX(row), caption(second, 38));
        gtk_box_append(GTK_BOX(row), w->fields[two]);
        name_control(w->fields[two], second);
    }
    gtk_box_append(GTK_BOX(side), row);
}
static GtkWidget *side_panel(OFWindow *w) {
    GtkWidget *side = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    gtk_box_append(GTK_BOX(side), w->fields[OF_SEARCH]);
    add_heading(side, "Glyph");
    add_row(w, side, OF_NAME, "Name", -1, NULL);
    add_row(w, side, OF_CODES, "Unicode", -1, NULL);
    add_row(w, side, OF_WIDTH, "Width", -1, NULL);
    add_row(w, side, OF_LEFT, "Left side", -1, NULL);
    add_row(w, side, OF_RIGHT, "Right side", -1, NULL);
    add_row(w, side, OF_LAYER, "Layer", -1, NULL);
    add_heading(side, "Selection");
    add_row(w, side, OF_X, "X", -1, NULL);
    add_row(w, side, OF_Y, "Y", -1, NULL);
    add_row(w, side, OF_PART, "Part", -1, NULL);
    add_heading(side, "Reshape");
    add_row(w, side, OF_STROKE, "Stroke", OF_OFFSET, "Offset");
    add_row(w, side, OF_CORNERS, "Corners", OF_SLANT, "Slant");
    add_heading(side, "Kerning");
    add_row(w, side, OF_KERN, "Pair", -1, NULL);
    add_row(w, side, OF_FIRST_GROUP, "As first", -1, NULL);
    add_row(w, side, OF_SECOND_GROUP, "As second", -1, NULL);
    w->message = gtk_label_new("");
    gtk_label_set_wrap(GTK_LABEL(w->message), TRUE);
    gtk_label_set_wrap_mode(GTK_LABEL(w->message), PANGO_WRAP_WORD_CHAR);
    gtk_label_set_selectable(GTK_LABEL(w->message), TRUE);
    gtk_label_set_xalign(GTK_LABEL(w->message), 0);
    gtk_label_set_max_width_chars(GTK_LABEL(w->message), 1);
    gtk_widget_add_css_class(w->message, "dim-label");
    gtk_widget_set_hexpand(w->message, TRUE);
    gtk_widget_set_vexpand(w->message, TRUE);
    gtk_widget_set_valign(w->message, GTK_ALIGN_END);
    gtk_widget_set_margin_top(w->message, 9);
    gtk_box_append(GTK_BOX(side), w->message);
    gtk_widget_set_size_request(side, 216, -1);
    gtk_widget_set_margin_start(side, 14);
    gtk_widget_set_margin_end(side, 14);
    gtk_widget_set_margin_top(side, 12);
    gtk_widget_set_margin_bottom(side, 12);
    GtkWidget *scroller = gtk_scrolled_window_new();
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroller), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroller), side);
    gtk_widget_set_hexpand(scroller, FALSE);
    return scroller;
}
static void build_fields(OFWindow *w) {
    static const char *const tips[OF_FIELD_COUNT] = {
        [OF_CODES] = "Characters that show this glyph, as code points such as 0041, separated by spaces.",
        [OF_PART] = "The name of the selected anchor, or the glyph of the selected component. With nothing selected, type a glyph name to add a component.",
        [OF_KERN] = "The space added between two letters. Click between them in the sample text first.",
        [OF_FIRST_GROUP] = "The kerning group of this glyph when it comes first in a pair. Glyphs of a group are kerned alike.",
        [OF_SECOND_GROUP] = "The kerning group of this glyph when it comes second in a pair. Glyphs of a group are kerned alike.",
        [OF_STROKE] = "Type a width to turn the contours into strokes with round ends and corners.",
        [OF_OFFSET] = "Type a distance to make the shapes bolder, or a negative one to make them lighter.",
        [OF_CORNERS] = "Type a radius to round the selected corners, or all of them.",
        [OF_SLANT] = "Type an angle in degrees to lean the glyph to the right. The baseline stays in place.",
        [OF_LAYER] = "The layer that shows behind the glyph. Type a new name to begin another one, and choose Copy to Layer.",
    };
    for (int i = 0; i < OF_FIELD_COUNT; ++i) {
        GtkWidget *field = w->fields[i] = i == OF_SEARCH ? gtk_search_entry_new() : gtk_entry_new();
        gtk_editable_set_width_chars(GTK_EDITABLE(field), 1);
        gtk_widget_set_hexpand(field, TRUE);
        gtk_widget_add_css_class(field, "of-field");
        gtk_widget_set_tooltip_text(field, tips[i]);
        g_signal_connect(field, "changed", G_CALLBACK(on_changed), w);
        GtkEventController *keys = gtk_event_controller_key_new();
        gtk_event_controller_set_propagation_phase(keys, GTK_PHASE_CAPTURE);
        g_signal_connect(keys, "key-pressed", G_CALLBACK(on_field_key), w);
        gtk_widget_add_controller(field, keys);
    }
    gtk_search_entry_set_placeholder_text(GTK_SEARCH_ENTRY(w->fields[OF_SEARCH]), "Search glyphs");
    name_control(w->fields[OF_SEARCH], "Search glyphs");
    gtk_entry_set_placeholder_text(GTK_ENTRY(w->fields[OF_SAMPLE]), "Sample text");
    name_control(w->fields[OF_SAMPLE], "Sample text");
}
static void build_canvas(OFWindow *w) {
    w->canvas = g_object_new(GTK_TYPE_DRAWING_AREA, "accessible-role", GTK_ACCESSIBLE_ROLE_APPLICATION, NULL);
    name_control(w->canvas, "Glyph editor");
    gtk_widget_set_focusable(w->canvas, TRUE);
    gtk_widget_set_hexpand(w->canvas, TRUE);
    gtk_widget_set_vexpand(w->canvas, TRUE);
    gtk_widget_set_overflow(w->canvas, GTK_OVERFLOW_HIDDEN);
    gtk_widget_set_size_request(w->canvas, 480, 300);
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(w->canvas), draw_canvas, w, NULL);
    g_signal_connect(w->canvas, "resize", G_CALLBACK(on_resize), w);
    GtkEventController *pointer = gtk_event_controller_legacy_new();
    g_signal_connect(pointer, "event", G_CALLBACK(on_pointer), w);
    gtk_widget_add_controller(w->canvas, pointer);
    GtkEventController *keys = gtk_event_controller_key_new();
    g_signal_connect(keys, "key-pressed", G_CALLBACK(on_canvas_key), w);
    g_signal_connect(keys, "key-released", G_CALLBACK(on_canvas_key_up), w);
    gtk_widget_add_controller(w->canvas, keys);
    GtkDropTarget *drop = gtk_drop_target_new(GDK_TYPE_FILE_LIST, GDK_ACTION_COPY);
    g_signal_connect(drop, "drop", G_CALLBACK(on_drop), w);
    gtk_widget_add_controller(w->canvas, GTK_EVENT_CONTROLLER(drop));
}
static void build_window(OFWindow *w) {
    add_style(".of-field { min-height: 26px; } .of-caption { font-size: smaller; opacity: 0.7; } .of-value { font-feature-settings: \"tnum\"; }"
        " .of-tool { min-width: 20px; min-height: 20px; padding: 5px 9px; } .of-writing { font-family: monospace; padding: 6px 16px; }");
    w->window = gtk_window_new();
    gtk_window_set_title(GTK_WINDOW(w->window), "OttoFont");
    gtk_window_set_default_size(GTK_WINDOW(w->window), 1180, 780);
    build_fields(w);
    build_canvas(w);
    w->model = g_menu_new();
    w->bar = gtk_popover_menu_bar_new_from_model(G_MENU_MODEL(w->model));
    w->tools = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 4);
    w->axes = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 16);
    gtk_widget_set_hexpand(w->axes, TRUE);
    gtk_widget_set_halign(w->axes, GTK_ALIGN_END);
    GtkWidget *top = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 16);
    gtk_box_append(GTK_BOX(top), w->tools);
    gtk_box_append(GTK_BOX(top), w->axes);
    gtk_widget_set_margin_start(top, 12);
    gtk_widget_set_margin_end(top, 14);
    gtk_widget_set_margin_top(top, 8);
    gtk_widget_set_margin_bottom(top, 8);
    GtkWidget *main = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    gtk_box_append(GTK_BOX(main), top);
    gtk_box_append(GTK_BOX(main), w->canvas);
    GtkWidget *sample = w->fields[OF_SAMPLE];
    gtk_widget_set_margin_start(sample, 12);
    gtk_widget_set_margin_end(sample, 12);
    gtk_widget_set_margin_top(sample, 8);
    gtk_widget_set_margin_bottom(sample, 10);
    gtk_box_append(GTK_BOX(main), sample);
    GtkWidget *content = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_box_append(GTK_BOX(content), main);
    gtk_box_append(GTK_BOX(content), gtk_separator_new(GTK_ORIENTATION_VERTICAL));
    gtk_box_append(GTK_BOX(content), side_panel(w));
    gtk_widget_set_vexpand(content, TRUE);
    GtkWidget *all = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    gtk_box_append(GTK_BOX(all), w->bar);
    gtk_box_append(GTK_BOX(all), content);
    gtk_window_set_child(GTK_WINDOW(w->window), all);
    w->actions = g_simple_action_group_new();
    GSimpleAction *run = g_simple_action_new("run", G_VARIANT_TYPE_INT32), *quit = g_simple_action_new("quit", NULL);
    g_signal_connect(run, "activate", G_CALLBACK(on_action), w);
    g_signal_connect(quit, "activate", G_CALLBACK(on_quit), w);
    g_action_map_add_action(G_ACTION_MAP(w->actions), G_ACTION(run));
    g_action_map_add_action(G_ACTION_MAP(w->actions), G_ACTION(quit));
    g_object_unref(run);
    g_object_unref(quit);
    gtk_widget_insert_action_group(w->window, "of", G_ACTION_GROUP(w->actions));
    GtkEventController *keys = gtk_event_controller_key_new();
    gtk_event_controller_set_propagation_phase(keys, GTK_PHASE_CAPTURE);
    g_signal_connect(keys, "key-pressed", G_CALLBACK(on_window_key), w);
    gtk_widget_add_controller(w->window, keys);
    g_signal_connect(w->window, "notify::focus-widget", G_CALLBACK(on_focus), w);
    g_signal_connect(w->window, "notify::is-active", G_CALLBACK(on_active), w);
    g_signal_connect(w->window, "close-request", G_CALLBACK(on_close), w);
}
static void item_free(gpointer data) { g_free(((OFItem *)data)->title); g_free(data); }
static void menu_free(gpointer data) {
    OFMenu *menu = data;
    g_free(menu->name);
    g_object_unref(menu->menu);
    g_object_unref(menu->section);
    g_free(menu);
}
OFWindow *of_open(int32_t visible) {
    if (visible && !start_gtk("ottofont", "OttoFont")) return NULL;
    OFWindow *w = g_new0(OFWindow, 1);
    g_queue_init(&w->events);
    w->steps = g_array_new(FALSE, FALSE, sizeof(OFStep));
    w->labels = g_ptr_array_new_with_free_func(g_free);
    w->menus = g_ptr_array_new_with_free_func(menu_free);
    w->items = g_ptr_array_new_with_free_func(item_free);
    w->buttons = g_ptr_array_new();
    w->sliders = g_array_new(FALSE, FALSE, sizeof(OFAxis));
    if (visible) build_window(w);
    return w;
}
void of_close(OFWindow *w) {
    if (!w) return;
    if (w->window) {
        if (w->leaving) g_source_remove(w->leaving);
        g_signal_handlers_disconnect_by_data(w->window, w);
        g_clear_weak_pointer(&w->focus);
        gtk_window_destroy(GTK_WINDOW(w->window));
        g_object_unref(w->model);
        g_object_unref(w->actions);
        while (g_main_context_iteration(NULL, FALSE)) {}
    }
    g_queue_clear_full(&w->events, event_free);
    g_array_free(w->steps, TRUE);
    g_array_free(w->sliders, TRUE);
    g_ptr_array_unref(w->labels);
    g_ptr_array_unref(w->menus);
    g_ptr_array_unref(w->items);
    g_ptr_array_unref(w->buttons);
    g_clear_pointer(&w->image, cairo_surface_destroy);
    g_free(w->image_path);
    g_free(w->taken);
    g_free(w->folder);
    g_free(w->edited_text);
    g_free(w);
}
static void new_section(OFMenu *menu) {
    g_clear_object(&menu->section);
    menu->section = g_menu_new();
    g_menu_append_section(menu->menu, NULL, G_MENU_MODEL(menu->section));
}
static OFMenu *menu_named(OFWindow *w, const char *name) {
    for (guint i = 0; i < w->menus->len; ++i) { OFMenu *menu = g_ptr_array_index(w->menus, i); if (!strcmp(menu->name, name)) return menu; }
    OFMenu *menu = g_new0(OFMenu, 1);
    menu->name = g_strdup(name);
    menu->menu = g_menu_new();
    new_section(menu);
    char *label = menu_label(name);
    g_menu_append_submenu(w->model, label, G_MENU_MODEL(menu->menu));
    g_free(label);
    g_ptr_array_add(w->menus, menu);
    return menu;
}
static void on_folder(GSimpleAction *action, GVariant *none, gpointer data);
void of_menu(OFWindow *w, const uint8_t *menu, int32_t menu_length, const uint8_t *title, int32_t length, uint32_t key, int32_t flags, int32_t command) {
    if (!w->window) return;
    char *name = string(menu, menu_length);
    OFMenu *into = menu_named(w, name);
    if (!length) new_section(into);
    else {
        OFItem *item = g_new0(OFItem, 1);
        item->title = string(title, length);
        item->command = command;
        item->key = key == 8 ? GDK_KEY_BackSpace : key == '\t' ? GDK_KEY_Tab : key == '\r' ? GDK_KEY_Return : key == 0x1b ? GDK_KEY_Escape : key ? gdk_unicode_to_keyval(key) : 0;
        item->modifiers = (flags & OF_SHIFT ? GDK_SHIFT_MASK : 0) | (flags & OF_OPTION ? GDK_ALT_MASK : 0) | (flags & OF_APPLE ? GDK_CONTROL_MASK : 0);
        append_item(into->section, item->title, "of.run", g_variant_new_int32((gint32)w->items->len), item->key == GDK_KEY_BackSpace ? GDK_KEY_Delete : item->key, item->modifiers);
        g_ptr_array_add(w->items, item);
        if (!strcmp(name, "File") && g_str_has_prefix(item->title, "Open")) {
            /* A UFO is a folder, and a file dialog on Linux cannot choose files and folders at once. */
            GSimpleAction *folder = g_simple_action_new("folder", NULL);
            g_signal_connect(folder, "activate", G_CALLBACK(on_folder), w);
            g_action_map_add_action(G_ACTION_MAP(w->actions), G_ACTION(folder));
            g_object_unref(folder);
            append_item(into->section, "Open UFO Folder…", "of.folder", NULL, 0, 0);
        }
    }
    g_free(name);
}

static void draw_symbol(GtkDrawingArea *area, cairo_t *c, int width, int height, gpointer data) {
    const char *symbol = data;
    GdkRGBA ink;
    gtk_widget_get_color(GTK_WIDGET(area), &ink);
    gdk_cairo_set_source_rgba(c, &ink);
    double scale = MIN(width, height) / 16.0;
    cairo_scale(c, scale, scale);
    cairo_set_line_width(c, 1.4);
    cairo_set_line_join(c, CAIRO_LINE_JOIN_ROUND);
    cairo_set_line_cap(c, CAIRO_LINE_CAP_ROUND);
    static const double arrow[][2] = {{4, 1.5}, {4, 13}, {6.8, 10.4}, {8.7, 14.6}, {10.6, 13.7}, {8.8, 9.7}, {12.6, 9.6}};
    if (!strcmp(symbol, "cursorarrow")) {
        for (guint i = 0; i < G_N_ELEMENTS(arrow); ++i) cairo_line_to(c, arrow[i][0], arrow[i][1]);
        cairo_close_path(c);
        cairo_fill(c);
    } else if (!strcmp(symbol, "pencil.tip")) {
        cairo_move_to(c, 8, 1.2);
        cairo_curve_to(c, 9.4, 4.4, 11.6, 7, 12.2, 9.6);
        cairo_line_to(c, 10.6, 12.6);
        cairo_line_to(c, 5.4, 12.6);
        cairo_line_to(c, 3.8, 9.6);
        cairo_curve_to(c, 4.4, 7, 6.6, 4.4, 8, 1.2);
        cairo_close_path(c);
        cairo_move_to(c, 8, 1.8);
        cairo_line_to(c, 8, 7.6);
        cairo_move_to(c, 5.4, 14.8);
        cairo_line_to(c, 10.6, 14.8);
        cairo_stroke(c);
        cairo_arc(c, 8, 8.4, 1.1, 0, 2 * G_PI);
        cairo_fill(c);
    } else if (!strcmp(symbol, "scissors")) {
        cairo_arc(c, 4.2, 12.4, 2, 0, 2 * G_PI);
        cairo_new_sub_path(c);
        cairo_arc(c, 11.8, 12.4, 2, 0, 2 * G_PI);
        cairo_move_to(c, 5.2, 10.6);
        cairo_line_to(c, 10.8, 1.4);
        cairo_move_to(c, 10.8, 10.6);
        cairo_line_to(c, 5.2, 1.4);
        cairo_stroke(c);
    } else if (!strcmp(symbol, "rectangle")) {
        cairo_rectangle(c, 1.7, 3.7, 12.6, 8.6);
        cairo_stroke(c);
    } else if (!strcmp(symbol, "circle")) {
        cairo_arc(c, 8, 8, 6, 0, 2 * G_PI);
        cairo_stroke(c);
    } else if (!strcmp(symbol, "ruler")) {
        cairo_translate(c, 8, 8);
        cairo_rotate(c, -G_PI / 4);
        cairo_rectangle(c, -7.4, -2.6, 14.8, 5.2);
        for (int i = -2; i <= 2; ++i) { cairo_move_to(c, i * 2.5, -2.6); cairo_line_to(c, i * 2.5, i % 2 ? -0.6 : 0.4); }
        cairo_stroke(c);
    } else if (!strcmp(symbol, "lasso")) {
        cairo_save(c);
        cairo_translate(c, 8, 6);
        cairo_scale(c, 6.3, 4.3);
        cairo_arc(c, 0, 0, 1, 0, 2 * G_PI);
        cairo_restore(c);
        cairo_new_sub_path(c);
        cairo_arc(c, 4.6, 10.4, 1.3, 0, 2 * G_PI);
        cairo_move_to(c, 5, 11.7);
        cairo_curve_to(c, 5.4, 13.6, 4.4, 14.4, 3, 14.8);
        cairo_stroke(c);
    }
}
void of_tool(OFWindow *w, const uint8_t *symbol, int32_t symbol_length, const uint8_t *title, int32_t length, int32_t command) {
    static const char *const known[] = {"cursorarrow", "pencil.tip", "scissors", "rectangle", "circle", "ruler", "lasso", NULL};
    if (!w->window) return;
    char *name = string(title, length), *picture = string(symbol, symbol_length);
    GtkWidget *button = gtk_toggle_button_new();
    if (g_strv_contains(known, picture)) {
        GtkWidget *drawing = gtk_drawing_area_new();
        gtk_widget_set_size_request(drawing, 16, 16);
        gtk_widget_set_halign(drawing, GTK_ALIGN_CENTER);
        gtk_widget_set_valign(drawing, GTK_ALIGN_CENTER);
        gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(drawing), draw_symbol, g_strdup(picture), g_free);
        gtk_button_set_child(GTK_BUTTON(button), drawing);
    } else gtk_button_set_label(GTK_BUTTON(button), name);
    gtk_widget_add_css_class(button, "of-tool");
    gtk_widget_set_focus_on_click(button, FALSE);
    gtk_widget_set_tooltip_text(button, name);
    name_control(button, name);
    g_object_set_data(G_OBJECT(button), "command", GINT_TO_POINTER(command));
    g_signal_connect(button, "clicked", G_CALLBACK(on_tool), w);
    gtk_box_append(GTK_BOX(w->tools), button);
    g_ptr_array_add(w->buttons, button);
    g_free(name);
    g_free(picture);
}
void of_show(OFWindow *w) {
    if (!w->window) return;
    OFMenu *file = menu_named(w, "File");
    new_section(file);
    append_item(file->section, "Quit", "of.quit", NULL, GDK_KEY_q, GDK_CONTROL_MASK);
    when_menus_close(w->bar, G_CALLBACK(on_menu_closed), w);
    gtk_window_present(GTK_WINDOW(w->window));
    focus_canvas(w);
    gint64 until = g_get_monotonic_time() + 3 * G_USEC_PER_SEC;
    while (gtk_widget_get_width(w->canvas) <= 0 && g_get_monotonic_time() < until) if (!g_main_context_iteration(NULL, FALSE)) g_usleep(1000);
}

static gboolean on_time(gpointer late) { *(gboolean *)late = TRUE; return G_SOURCE_REMOVE; }
void of_wait(OFWindow *w, double seconds) {
    if (!w->window) return;
    if (g_queue_is_empty(&w->events)) {
        gboolean late = FALSE;
        guint timer = g_timeout_add((guint)CLAMP(seconds * 1000, 0, 60000), on_time, &late);
        while (!late && g_queue_is_empty(&w->events)) g_main_context_iteration(NULL, TRUE);
        if (!late) g_source_remove(timer);
    }
    /* Bound event processing so a continuous drag cannot starve redraws. */
    gint64 until = g_get_monotonic_time() + 8000;
    while (g_get_monotonic_time() < until && g_main_context_iteration(NULL, FALSE)) {}
}
int32_t of_next(OFWindow *w, int32_t *kind, int32_t *code, int32_t *clicks, int32_t *flags, double *x, double *y, double *dx, double *dy) {
    OFEvent *e = g_queue_pop_head(&w->events);
    if (!e) return 0;
    *kind = e->kind; *code = e->code; *clicks = e->clicks; *flags = e->modifiers;
    *x = e->x; *y = e->y; *dx = e->dx; *dy = e->dy;
    g_free(w->taken);
    w->taken = g_steal_pointer(&e->text);
    event_free(e);
    return 1;
}
int32_t of_event_text(OFWindow *w, uint8_t *bytes, int32_t capacity) { return give(w->taken ? w->taken : "", bytes, capacity); }
double of_width(OFWindow *w) { return w->canvas ? gtk_widget_get_width(w->canvas) : 0; }
double of_height(OFWindow *w) { return w->canvas ? gtk_widget_get_height(w->canvas) : 0; }

void of_begin(OFWindow *w) { g_array_set_size(w->steps, 0); g_ptr_array_set_size(w->labels, 0); }
void of_step(OFWindow *w, int32_t kind, double x, double y, double a, double b, double c, double d, int32_t color) {
    OFStep step = {kind, color, -1, {x, y, a, b, c, d}};
    g_array_append_val(w->steps, step);
}
void of_label(OFWindow *w, const uint8_t *bytes, int32_t length) {
    if (!w->steps->len) return;
    g_array_index(w->steps, OFStep, w->steps->len - 1).label = (int32_t)w->labels->len;
    g_ptr_array_add(w->labels, string(bytes, length));
}
void of_end(OFWindow *w) { if (w->canvas) gtk_widget_queue_draw(w->canvas); }
void of_set_field(OFWindow *w, int32_t which, const uint8_t *bytes, int32_t length, int32_t enabled) {
    if (!w->window || which < 0 || which >= OF_FIELD_COUNT) return;
    GtkWidget *field = w->fields[which];
    gboolean typing = field_of(w, w->focus) == which;
    if (typing && (w->edited[which] || which == OF_SEARCH || which == OF_SAMPLE)) return;
    char *text = string(bytes, length);
    w->setting = TRUE;
    if (strcmp(gtk_editable_get_text(GTK_EDITABLE(field)), text)) gtk_editable_set_text(GTK_EDITABLE(field), text);
    w->setting = FALSE;
    g_free(text);
    if (typing && !enabled) focus_canvas(w);
    gtk_widget_set_sensitive(field, enabled != 0);
}
void of_message(OFWindow *w, const uint8_t *bytes, int32_t length) {
    if (!w->window) return;
    char *text = string(bytes, length);
    if (strcmp(gtk_label_get_text(GTK_LABEL(w->message)), text)) {
        gtk_label_set_text(GTK_LABEL(w->message), text);
        if (*text) gtk_accessible_announce(GTK_ACCESSIBLE(w->message), text, GTK_ACCESSIBLE_ANNOUNCEMENT_PRIORITY_MEDIUM);
    }
    g_free(text);
}
void of_title(OFWindow *w, const uint8_t *bytes, int32_t length, int32_t edited) {
    if (!w->window) return;
    char *text = string(bytes, length), *title = g_strconcat(edited ? "• " : "", text, NULL);
    if (g_strcmp0(gtk_window_get_title(GTK_WINDOW(w->window)), title)) gtk_window_set_title(GTK_WINDOW(w->window), title);
    g_free(title);
    g_free(text);
}
void of_axis_count(OFWindow *w, int32_t count) {
    if (!w->window) return;
    while (w->sliders->len > (guint)MAX(0, count)) {
        gtk_box_remove(GTK_BOX(w->axes), g_array_index(w->sliders, OFAxis, w->sliders->len - 1).row);
        g_array_set_size(w->sliders, w->sliders->len - 1);
        if (!w->focus) focus_canvas(w);
    }
    while (w->sliders->len < (guint)MAX(0, count)) {
        OFAxis axis = {gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6), caption("", -1), gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0, 1, 1), caption("", 30)};
        gtk_label_set_ellipsize(GTK_LABEL(axis.name), PANGO_ELLIPSIZE_END);
        gtk_scale_set_draw_value(GTK_SCALE(axis.slider), FALSE);
        gtk_range_set_round_digits(GTK_RANGE(axis.slider), -1);
        gtk_widget_set_size_request(axis.slider, 120, -1);
        gtk_widget_add_css_class(axis.value, "of-value");
        g_object_set_data(G_OBJECT(axis.slider), "axis", GINT_TO_POINTER((int)w->sliders->len));
        g_signal_connect(axis.slider, "value-changed", G_CALLBACK(on_slide), w);
        gtk_box_append(GTK_BOX(axis.row), axis.name);
        gtk_box_append(GTK_BOX(axis.row), axis.slider);
        gtk_box_append(GTK_BOX(axis.row), axis.value);
        gtk_box_append(GTK_BOX(w->axes), axis.row);
        g_array_append_val(w->sliders, axis);
    }
}
void of_axis(OFWindow *w, int32_t which, const uint8_t *name, int32_t length, double low, double value, double high) {
    if (!w->window || which < 0 || (guint)which >= w->sliders->len) return;
    OFAxis *axis = &g_array_index(w->sliders, OFAxis, which);
    char *title = string(name, length), *shown = g_strdup_printf("%.0f", value);
    gtk_label_set_text(GTK_LABEL(axis->name), title);
    name_control(axis->slider, title);
    gtk_label_set_text(GTK_LABEL(axis->value), shown);
    w->setting = TRUE;
    gtk_adjustment_configure(gtk_range_get_adjustment(GTK_RANGE(axis->slider)), value, low, MAX(low, high), (high - low) / 100, (high - low) / 10, 0);
    w->setting = FALSE;
    g_free(title);
    g_free(shown);
}
void of_select_tool(OFWindow *w, int32_t which) {
    for (guint i = 0; i < w->buttons->len; ++i) gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(g_ptr_array_index(w->buttons, i)), (int32_t)i == which);
}

typedef struct { gboolean done; int button; GFile *file; } Answer;
static void await(Answer *answer) { while (!answer->done) g_main_context_iteration(NULL, TRUE); }
static void on_button(GObject *dialog, GAsyncResult *result, gpointer data) {
    Answer *answer = data;
    answer->button = gtk_alert_dialog_choose_finish(GTK_ALERT_DIALOG(dialog), result, NULL);
    answer->done = TRUE;
}
/* GTK shows the default button last, but the caller supplies it first. */
static int ask(GtkWindow *parent, const char *title, const char *detail, const char *const *names) {
    int count = (int)g_strv_length((char **)names), cancel = -1;
    const char **shown = g_new0(const char *, count + 1);
    for (int i = 0; i < count; ++i) {
        shown[count - 1 - i] = names[i];
        if (!strcmp(names[i], "Cancel") || !strcmp(names[i], "Keep Editing")) cancel = count - 1 - i;
    }
    GtkAlertDialog *dialog = gtk_alert_dialog_new("%s", title);
    gtk_alert_dialog_set_detail(dialog, detail);
    gtk_alert_dialog_set_buttons(dialog, shown);
    gtk_alert_dialog_set_default_button(dialog, count - 1);
    if (cancel >= 0) gtk_alert_dialog_set_cancel_button(dialog, cancel);
    Answer answer = {0};
    gtk_alert_dialog_choose(dialog, parent, NULL, on_button, &answer);
    await(&answer);
    g_object_unref(dialog);
    g_free(shown);
    return answer.button < 0 ? -1 : count - 1 - answer.button;
}
int32_t of_ask(OFWindow *w, const uint8_t *title, int32_t title_length, const uint8_t *detail, int32_t detail_length,
    const uint8_t *first, int32_t first_length, const uint8_t *second, int32_t second_length, const uint8_t *third, int32_t third_length) {
    if (!w->window) return -1;
    char *text = string(title, title_length), *more = string(detail, detail_length);
    char *all[] = {string(first, first_length), string(second, second_length), string(third, third_length)};
    const char *names[4] = {NULL};
    int place[3], count = 0;
    for (int i = 0; i < 3; ++i) if (*all[i]) { names[count] = all[i]; place[count++] = i; }
    if (!count) names[count++] = "OK";
    int pressed = ask(GTK_WINDOW(w->window), text, more, names);
    for (int i = 0; i < 3; ++i) g_free(all[i]);
    g_free(text);
    g_free(more);
    return pressed < 0 || !place[pressed] ? pressed : place[pressed];
}
static void on_file(GObject *dialog, GAsyncResult *result, gpointer data) {
    Answer *answer = data;
    GTask *task = G_TASK(result);
    gpointer source = g_task_get_source_tag(task);
    GtkFileDialog *files = GTK_FILE_DIALOG(dialog);
    if (source == gtk_file_dialog_save) answer->file = gtk_file_dialog_save_finish(files, result, NULL);
    else if (source == gtk_file_dialog_select_folder) answer->file = gtk_file_dialog_select_folder_finish(files, result, NULL);
    else answer->file = gtk_file_dialog_open_finish(files, result, NULL);
    answer->done = TRUE;
}
/* A UFO is a folder. A file chosen inside one stands for all of it. */
static char *whole_font(char *path) {
    static const char *const folders[] = {".ufo", ".UFO", ".fontra", ".glyphspackage"};
    for (char *up = g_path_get_dirname(path), *next; ; up = next) {
        for (guint i = 0; i < G_N_ELEMENTS(folders); ++i) if (g_str_has_suffix(up, folders[i])) { g_free(path); return up; }
        next = g_path_get_dirname(up);
        gboolean top = !strcmp(next, up);
        g_free(up);
        if (top) { g_free(next); return path; }
    }
}
enum { ASK_FOLDER = 100 };
static char *ask_file(OFWindow *w, int32_t kind, const char *name) {
    static const char *const fonts[] = {"ttf", "otf", "ttc", "otc", "woff", "woff2", "designspace", "glyphs", "plist", "fontra", NULL};
    static const char *const endings[] = {"ufo", "ttf", "otf", "svg"};
    GtkFileDialog *dialog = gtk_file_dialog_new();
    gtk_file_dialog_set_modal(dialog, TRUE);
    use_folder(dialog, &w->folder);
    GtkFileFilter *usual = kind == 0 ? filter("Fonts, or a file inside a UFO", fonts, NULL)
        : kind == 5 ? filter("SVG files", (const char *const[]){"svg", NULL}, NULL) : kind == 6 ? filter("Pictures", NULL, "image/*") : NULL;
    if (usual) use_filter(dialog, usual);
    const char *ending = kind >= 1 && kind <= 4 ? endings[kind - 1] : NULL;
    Answer answer = {0};
    GtkWindow *parent = GTK_WINDOW(w->window);
    if (ending) {
        char *full = g_strdup_printf("%s.%s", *name ? name : "Untitled", ending);
        gtk_file_dialog_set_initial_name(dialog, full);
        g_free(full);
        gtk_file_dialog_save(dialog, parent, NULL, on_file, &answer);
    } else if (kind == ASK_FOLDER) {
        gtk_file_dialog_set_title(dialog, "Open UFO Folder");
        gtk_file_dialog_select_folder(dialog, parent, NULL, on_file, &answer);
    } else gtk_file_dialog_open(dialog, parent, NULL, on_file, &answer);
    await(&answer);
    g_object_unref(dialog);
    char *path = answer.file ? g_file_get_path(answer.file) : NULL;
    g_clear_object(&answer.file);
    if (!path) return NULL;
    if (kind == 0) path = whole_font(path);
    if (ending) {
        const char *dot = strrchr(path, '.');
        if (!dot || g_ascii_strcasecmp(dot + 1, ending)) {
            char *full = g_strdup_printf("%s.%s", path, ending);
            g_free(path);
            path = full;
            /* The overwrite check ran before the extension was added. */
            const char *const names[] = {"Replace", "Cancel", NULL};
            char *base = g_path_get_basename(path), *title = g_strdup_printf("Replace “%s”?", base);
            gboolean keep = g_file_test(path, G_FILE_TEST_EXISTS) && ask(parent, title, "A file with this name already exists.", names) != 0;
            g_free(title);
            g_free(base);
            if (keep) g_clear_pointer(&path, g_free);
        }
    }
    if (path) keep_folder(&w->folder, path);
    return path;
}
int32_t of_ask_file(OFWindow *w, int32_t kind, const uint8_t *name, int32_t name_length, uint8_t *bytes, int32_t capacity) {
    if (!w->window) return -1;
    char *usual = string(name, name_length), *path = ask_file(w, kind, usual);
    int32_t length = path ? give(path, bytes, capacity) : -1;
    g_free(usual);
    g_free(path);
    return length;
}
static void on_folder(GSimpleAction *action, GVariant *none, gpointer data) {
    (void)action; (void)none;
    char *path = ask_file(data, ASK_FOLDER, "");
    if (path) add(data, OF_FILE)->text = path;
}

typedef struct {
    GtkWidget *window, *view, *bar, *search;
    GtkTextBuffer *text;
    char *before;
    gboolean done, applied;
} Editor;
static char *written(Editor *e) {
    GtkTextIter start, end;
    gtk_text_buffer_get_bounds(e->text, &start, &end);
    return gtk_text_buffer_get_text(e->text, &start, &end, TRUE);
}
static void on_apply(GtkButton *button, gpointer data) { (void)button; Editor *e = data; e->applied = e->done = TRUE; }
static void cancel(Editor *e) {
    char *now = written(e);
    const char *const names[] = {"Keep Editing", "Discard", NULL};
    e->done = !strcmp(now, e->before) || ask(GTK_WINDOW(e->window), "Discard your changes to this text?", "", names) == 1;
    g_free(now);
}
static void on_cancel(GtkButton *button, gpointer data) { (void)button; cancel(data); }
static gboolean on_editor_close(GtkWindow *window, gpointer data) { (void)window; cancel(data); return TRUE; }
static void find(Editor *e, gboolean back, gboolean typed) {
    const char *wanted = gtk_editable_get_text(GTK_EDITABLE(e->search));
    GtkTextIter low, high, start, end;
    gtk_text_buffer_get_selection_bounds(e->text, &low, &high);
    gboolean found = FALSE;
    if (*wanted) {
        GtkTextSearchFlags flags = GTK_TEXT_SEARCH_TEXT_ONLY | GTK_TEXT_SEARCH_CASE_INSENSITIVE;
        if (back) {
            found = gtk_text_iter_backward_search(&low, wanted, flags, &start, &end, NULL);
            if (!found) { gtk_text_buffer_get_end_iter(e->text, &high); found = gtk_text_iter_backward_search(&high, wanted, flags, &start, &end, NULL); }
        } else {
            found = gtk_text_iter_forward_search(typed ? &low : &high, wanted, flags, &start, &end, NULL);
            if (!found) { gtk_text_buffer_get_start_iter(e->text, &low); found = gtk_text_iter_forward_search(&low, wanted, flags, &start, &end, NULL); }
        }
    }
    if (found) {
        gtk_text_buffer_select_range(e->text, &start, &end);
        gtk_text_view_scroll_to_mark(GTK_TEXT_VIEW(e->view), gtk_text_buffer_get_insert(e->text), 0.1, FALSE, 0, 0);
    }
    if (found || !*wanted) gtk_widget_remove_css_class(e->search, "error"); else gtk_widget_add_css_class(e->search, "error");
}
static void on_find_typed(GtkEditable *search, gpointer data) { (void)search; find(data, FALSE, TRUE); }
static void on_find_next(GtkSearchEntry *search, gpointer data) { (void)search; find(data, FALSE, FALSE); }
static void on_find_previous(GtkSearchEntry *search, gpointer data) { (void)search; find(data, TRUE, FALSE); }
static void show_find(Editor *e, gboolean shown) {
    gtk_revealer_set_reveal_child(GTK_REVEALER(e->bar), shown);
    gtk_widget_grab_focus(shown ? e->search : e->view);
}
static void on_find(GtkButton *button, gpointer data) { (void)button; show_find(data, TRUE); }
static gboolean on_editor_key(GtkEventControllerKey *keys, guint pressed, guint code, GdkModifierType state, gpointer data) {
    (void)keys; (void)code;
    Editor *e = data;
    GdkModifierType held = state & held_keys;
    guint key = gdk_keyval_to_lower(pressed);
    if (pressed == GDK_KEY_Escape && !held) {
        if (gtk_revealer_get_reveal_child(GTK_REVEALER(e->bar))) show_find(e, FALSE); else cancel(e);
        return TRUE;
    }
    if (held == GDK_CONTROL_MASK && (pressed == GDK_KEY_Return || pressed == GDK_KEY_KP_Enter)) { on_apply(NULL, e); return TRUE; }
    if (held == GDK_CONTROL_MASK && key == GDK_KEY_f) { show_find(e, TRUE); return TRUE; }
    if (held & GDK_CONTROL_MASK && !(held & GDK_ALT_MASK) && key == GDK_KEY_g) { find(e, (held & GDK_SHIFT_MASK) != 0, FALSE); return TRUE; }
    return FALSE;
}
int32_t of_edit_text(OFWindow *w, const uint8_t *title, int32_t title_length, const uint8_t *detail, int32_t detail_length,
    const uint8_t *text, int32_t length) {
    if (!w->window) return 0;
    char *name = string(title, title_length), *note = string(detail, detail_length);
    Editor e = {.window = gtk_window_new(), .view = gtk_text_view_new(), .bar = gtk_revealer_new(), .search = gtk_search_entry_new(), .before = string(text, length)};
    gtk_window_set_title(GTK_WINDOW(e.window), name);
    gtk_window_set_modal(GTK_WINDOW(e.window), TRUE);
    gtk_window_set_transient_for(GTK_WINDOW(e.window), GTK_WINDOW(w->window));
    gtk_window_set_default_size(GTK_WINDOW(e.window), 680, 560);
    e.text = gtk_text_view_get_buffer(GTK_TEXT_VIEW(e.view));
    gtk_text_buffer_begin_irreversible_action(e.text);
    gtk_text_buffer_set_text(e.text, e.before, -1);
    gtk_text_buffer_end_irreversible_action(e.text);
    GtkTextIter start;
    gtk_text_buffer_get_start_iter(e.text, &start);
    gtk_text_buffer_place_cursor(e.text, &start);
    gtk_widget_add_css_class(e.view, "of-writing");
    gtk_widget_set_direction(e.view, GTK_TEXT_DIR_LTR);
    name_control(e.view, name);
    GtkWidget *scroller = gtk_scrolled_window_new();
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroller), e.view);
    gtk_widget_set_vexpand(scroller, TRUE);
    GtkWidget *label = gtk_label_new(note);
    gtk_label_set_wrap(GTK_LABEL(label), TRUE);
    gtk_label_set_xalign(GTK_LABEL(label), 0);
    gtk_widget_add_css_class(label, "dim-label");
    gtk_widget_set_margin_start(label, 16);
    gtk_widget_set_margin_end(label, 16);
    gtk_widget_set_margin_top(label, 14);
    gtk_widget_set_margin_bottom(label, 12);
    gtk_widget_set_margin_start(e.search, 16);
    gtk_widget_set_margin_end(e.search, 16);
    gtk_widget_set_margin_bottom(e.search, 10);
    name_control(e.search, "Find");
    gtk_revealer_set_child(GTK_REVEALER(e.bar), e.search);
    g_signal_connect(e.search, "changed", G_CALLBACK(on_find_typed), &e);
    g_signal_connect(e.search, "activate", G_CALLBACK(on_find_next), &e);
    g_signal_connect(e.search, "next-match", G_CALLBACK(on_find_next), &e);
    g_signal_connect(e.search, "previous-match", G_CALLBACK(on_find_previous), &e);
    GtkWidget *buttons = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10), *search = gtk_button_new_with_label("Find");
    GtkWidget *leave = gtk_button_new_with_label("Cancel"), *apply = gtk_button_new_with_label("Apply");
    gtk_widget_set_tooltip_text(search, "Ctrl+F");
    gtk_widget_set_tooltip_text(apply, "Ctrl+Enter");
    gtk_widget_add_css_class(apply, "suggested-action");
    gtk_widget_set_hexpand(leave, TRUE);
    gtk_widget_set_halign(leave, GTK_ALIGN_END);
    g_signal_connect(search, "clicked", G_CALLBACK(on_find), &e);
    g_signal_connect(leave, "clicked", G_CALLBACK(on_cancel), &e);
    g_signal_connect(apply, "clicked", G_CALLBACK(on_apply), &e);
    gtk_box_append(GTK_BOX(buttons), search);
    gtk_box_append(GTK_BOX(buttons), leave);
    gtk_box_append(GTK_BOX(buttons), apply);
    gtk_widget_set_margin_start(buttons, 16);
    gtk_widget_set_margin_end(buttons, 16);
    gtk_widget_set_margin_top(buttons, 12);
    gtk_widget_set_margin_bottom(buttons, 14);
    GtkWidget *all = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    gtk_box_append(GTK_BOX(all), label);
    gtk_box_append(GTK_BOX(all), e.bar);
    gtk_box_append(GTK_BOX(all), scroller);
    gtk_box_append(GTK_BOX(all), buttons);
    gtk_window_set_child(GTK_WINDOW(e.window), all);
    GtkEventController *keys = gtk_event_controller_key_new();
    gtk_event_controller_set_propagation_phase(keys, GTK_PHASE_CAPTURE);
    g_signal_connect(keys, "key-pressed", G_CALLBACK(on_editor_key), &e);
    gtk_widget_add_controller(e.window, keys);
    g_signal_connect(e.window, "close-request", G_CALLBACK(on_editor_close), &e);
    gtk_window_present(GTK_WINDOW(e.window));
    gtk_widget_grab_focus(e.view);
    while (!e.done) g_main_context_iteration(NULL, TRUE);
    g_free(w->edited_text);
    w->edited_text = written(&e);
    g_signal_handlers_disconnect_by_data(e.window, &e);
    g_signal_handlers_disconnect_by_data(e.search, &e);
    gtk_window_destroy(GTK_WINDOW(e.window));
    g_free(e.before);
    g_free(name);
    g_free(note);
    return e.applied;
}
int32_t of_edited_length(OFWindow *w) { return (int32_t)MIN((gsize)G_MAXINT32, w->edited_text ? strlen(w->edited_text) : 0); }
int32_t of_edited(OFWindow *w, uint8_t *bytes, int32_t capacity) { return give(w->edited_text ? w->edited_text : "", bytes, capacity); }
