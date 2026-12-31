/* Some Linux desktops control window placement, so the panels open inside the main window. */
#include <math.h>
#include "../platform.h"
#include "gtk_common.h"

int32_t ot_font_families(uint8_t *buffer, int32_t capacity);

enum { PANEL_TYPE, PANEL_CHARACTERS, PANEL_PARAGRAPH, PANEL_SHAPE, PANEL_EFFECTS, PANEL_COUNT };
enum { PANEL_WIDTH = 384 };
typedef struct { int32_t start, end; char *text; } OTEdit;
typedef struct { int32_t kind; char *path; } OTFile;
typedef struct { double x, y; char *label; } OTMark;
typedef struct { int32_t flags; double x, y; } OTInput;
typedef struct { char tag[5]; gboolean required; } OTFeature;
struct OTWindow {
    GtkWidget *window, *bar, *focus, *preview, *input, *hollow;
    GtkTextBuffer *text;
    GtkWidget *summary, *hint, *size_value, *font_name, *fallback, *script_name, *direction, *position, *position_label;
    GtkWidget *samples, *preferred, *size, *overlays, *origins, *styles[4], *alignments[4], *add_font;
    GtkStringList *families;
    GtkWidget *writing_mode, *justify;
    GtkWidget *side, *panels, *panel_title, *openers[PANEL_COUNT];
    int panel;
    GtkWidget *faces, *presets, *variations, *axes, *feature_menu, *feature, *apply, *status, *language, *hinting;
    GPtrArray *sliders;
    GtkWidget *spacing[6], *tab_stops, *line_limit, *overflow, *line_breaks, *hyphens, *direction2, *punctuation, *autospace, *ruby, *palette, *palette_row;
    GtkWidget *fill, *box, *highlight, *highlight_mode, *effects[OT_EFFECT_COUNT], *colors[OT_COLOR_COUNT];
    GtkWidget *line_style, *line_colored, *raise, *emphasis, *emphasis_open, *emphasis_colored, *digits, *combine;
    GtkWidget *shape, *path_field, *path_note;
    GPtrArray *sample_texts, *edits, *files, *marks;
    GArray *features, *stops, *selection;
    GQueue input_events;
    graphene_rect_t caret;
    double pointer_x, pointer_y, scroll;
    cairo_surface_t *bitmap;
    double bitmap_width, bitmap_height;
    char *shown_language, *folder, *exported, *taken_name;
    uint32_t ink;
    int32_t events, pressed, taken_kind, caret_face, gpu_shaping;
    gboolean language_edited, has_patterns, asking;
    guint leaving;
};
/* Nested updates to controls must not generate user input. */
static int quiet;

static int32_t give(const char *text, uint8_t *bytes, int32_t capacity) {
    size_t length = strlen(text);
    if (capacity < 0 || length > (size_t)capacity) return 0;
    memcpy(bytes, text, length);
    return (int32_t)length;
}
static void edit_free(gpointer data) { g_free(((OTEdit *)data)->text); g_free(data); }
static void file_free(gpointer data) { g_free(((OTFile *)data)->path); g_free(data); }
static void mark_free(gpointer data) { g_free(((OTMark *)data)->label); g_free(data); }
static void changed(OTWindow *w) { if (!quiet) w->events |= OT_CHANGED; }

static int32_t chosen(GtkWidget *menu) { guint item = gtk_drop_down_get_selected(GTK_DROP_DOWN(menu)); return item == GTK_INVALID_LIST_POSITION ? -1 : (int32_t)item; }
static void choose(GtkWidget *menu, int32_t item) { ++quiet; gtk_drop_down_set_selected(GTK_DROP_DOWN(menu), item < 0 ? GTK_INVALID_LIST_POSITION : (guint)item); --quiet; }
static GtkStringList *items_of(GtkWidget *menu) { return GTK_STRING_LIST(gtk_drop_down_get_model(GTK_DROP_DOWN(menu))); }
static int32_t item_count(GtkWidget *menu) { return (int32_t)g_list_model_get_n_items(gtk_drop_down_get_model(GTK_DROP_DOWN(menu))); }
static void add_choice(GtkWidget *menu, const char *title) { ++quiet; gtk_string_list_append(items_of(menu), title); --quiet; }
static void clear_choices(GtkWidget *menu) { ++quiet; gtk_string_list_splice(items_of(menu), 0, (guint)item_count(menu), NULL); --quiet; }
static gboolean is_on(GtkWidget *control) {
    return GTK_IS_CHECK_BUTTON(control) ? gtk_check_button_get_active(GTK_CHECK_BUTTON(control)) : gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(control));
}
static void turn(GtkWidget *control, gboolean on) {
    ++quiet;
    if (GTK_IS_CHECK_BUTTON(control)) gtk_check_button_set_active(GTK_CHECK_BUTTON(control), on); else gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(control), on);
    --quiet;
}
static double value_of(GtkWidget *slider) { return gtk_range_get_value(GTK_RANGE(slider)); }
static void set_value(GtkWidget *slider, double value) { ++quiet; gtk_range_set_value(GTK_RANGE(slider), value); --quiet; }
static void set_readout(GtkWidget *slider, const char *text) { gtk_label_set_text(GTK_LABEL(g_object_get_data(G_OBJECT(slider), "readout")), text); }
static int tag_of(gpointer control) { return GPOINTER_TO_INT(g_object_get_data(G_OBJECT(control), "tag")); }
static void set_tag(GtkWidget *control, int tag) { g_object_set_data(G_OBJECT(control), "tag", GINT_TO_POINTER(tag)); }
static uint32_t packed(const GdkRGBA *color) {
    const float parts[4] = {color->red, color->green, color->blue, color->alpha};
    uint32_t rgba = 0;
    for (int i = 0; i < 4; ++i) rgba = rgba << 8 | (uint32_t)lroundf(CLAMP(parts[i], 0, 1) * 255);
    return rgba;
}
static uint32_t color_of(GtkWidget *well) { return packed(gtk_color_dialog_button_get_rgba(GTK_COLOR_DIALOG_BUTTON(well))); }
static void set_color(GtkWidget *well, uint32_t rgba) {
    GdkRGBA color = {(float)(rgba >> 24) / 255, (float)(rgba >> 16 & 255) / 255, (float)(rgba >> 8 & 255) / 255, (float)(rgba & 255) / 255};
    ++quiet;
    gtk_color_dialog_button_set_rgba(GTK_COLOR_DIALOG_BUTTON(well), &color);
    --quiet;
}
static void show_hint(OTWindow *w, const char *text, const char *tone) {
    gtk_label_set_text(GTK_LABEL(w->hint), text);
    gtk_widget_set_tooltip_text(w->hint, text);
    gtk_widget_remove_css_class(w->hint, "ot-warning");
    gtk_widget_remove_css_class(w->hint, "ot-error");
    if (tone) gtk_widget_add_css_class(w->hint, tone);
}

/* Edit offsets refer to UTF-8 bytes in the text before the edit. */
static int32_t bytes_before(OTWindow *w, const GtkTextIter *at) {
    GtkTextIter start;
    gtk_text_buffer_get_start_iter(w->text, &start);
    char *text = gtk_text_buffer_get_text(w->text, &start, at, TRUE);
    int32_t length = (int32_t)strlen(text);
    g_free(text);
    return length;
}
static char *whole_text(OTWindow *w) {
    GtkTextIter start, end;
    gtk_text_buffer_get_bounds(w->text, &start, &end);
    return gtk_text_buffer_get_text(w->text, &start, &end, TRUE);
}
static void record(OTWindow *w, int32_t start, int32_t end, const char *text, int length) {
    OTEdit *edit = g_new(OTEdit, 1);
    *edit = (OTEdit){start, end, g_strndup(text, (gsize)length)};
    g_ptr_array_add(w->edits, edit);
    choose(w->samples, 0);
    w->events |= OT_TEXT | OT_CHANGED;
}
static void on_insert(GtkTextBuffer *buffer, GtkTextIter *at, char *text, int length, gpointer data) {
    (void)buffer;
    OTWindow *w = data;
    if (length < 0) length = (int)strlen(text);
    if (quiet || !length) return;
    int32_t place = bytes_before(w, at);
    record(w, place, place, text, length);
}
static void on_delete(GtkTextBuffer *buffer, GtkTextIter *start, GtkTextIter *end, gpointer data) {
    (void)buffer;
    if (!quiet && !gtk_text_iter_equal(start, end)) record(data, bytes_before(data, start), bytes_before(data, end), "", 0);
}
static void on_text_changed(GtkTextBuffer *buffer, gpointer data) { gtk_widget_set_visible(((OTWindow *)data)->hollow, gtk_text_buffer_get_char_count(buffer) == 0); }
/* Preedit text hides the placeholder before the input method commits it to the buffer. */
static void on_preedit(GtkTextView *view, const char *preedit, gpointer data) {
    (void)view;
    gtk_widget_set_visible(((OTWindow *)data)->hollow, !*preedit && gtk_text_buffer_get_char_count(((OTWindow *)data)->text) == 0);
}
static void on_mark(GtkTextBuffer *buffer, GtkTextIter *at, GtkTextMark *mark, gpointer data) {
    (void)at;
    if (!quiet && (mark == gtk_text_buffer_get_insert(buffer) || mark == gtk_text_buffer_get_selection_bound(buffer)))
        ((OTWindow *)data)->events |= OT_SELECT | OT_CHANGED;
}
static void on_cursor(GObject *buffer, GParamSpec *spec, gpointer data) { (void)buffer; (void)spec; if (!quiet) ((OTWindow *)data)->events |= OT_SELECT | OT_CHANGED; }
static int32_t sample_shown(OTWindow *w) {
    char *now = whole_text(w);
    int32_t found = 0;
    for (guint i = 0; i < w->sample_texts->len && !found; ++i) if (!strcmp(now, g_ptr_array_index(w->sample_texts, i))) found = (int32_t)i + 1;
    g_free(now);
    return found;
}
static void on_sample(GObject *menu, GParamSpec *spec, gpointer data) {
    (void)spec;
    OTWindow *w = data;
    if (quiet) return;
    int32_t item = chosen(GTK_WIDGET(menu)), now = sample_shown(w);
    /* Index zero means the text matches no sample. */
    if (item < 1 || item == now) { choose(w->samples, now); return; }
    const char *text = g_ptr_array_index(w->sample_texts, item - 1);
    /* Enable ruby for annotated samples so the preview hides the markup. */
    if (*text == '{') turn(w->ruby, TRUE);
    ot_set_input(w, (const uint8_t *)text, (int32_t)strlen(text));
}

static void on_focus(GtkWindow *window, GParamSpec *spec, gpointer data) {
    (void)spec;
    OTWindow *w = data;
    GtkWidget *to = gtk_window_get_focus(window);
    if (to && !is_in_menus(to, w->bar)) g_set_weak_pointer(&w->focus, to);
}
static gboolean leave_menus(gpointer data) {
    OTWindow *w = data;
    w->leaving = 0;
    if (!has_open_menu(w->bar)) focus_again(w->focus ? w->focus : w->input);
    return G_SOURCE_REMOVE;
}
static void on_menu_closed(GtkPopover *menu, gpointer data) { (void)menu; OTWindow *w = data; if (!w->leaving) w->leaving = g_idle_add(leave_menus, w); }

/* The preview stays alive while a file dialog is open. */
typedef struct { OTWindow *w; int32_t kind; const char *ending; char *path; } Question;
static void add_file(OTWindow *w, const char *path, int32_t kind) {
    OTFile *file = g_new(OTFile, 1);
    *file = (OTFile){kind, g_strdup(path)};
    g_ptr_array_add(w->files, file);
    w->events |= OT_FILES | OT_CHANGED;
}
static void on_files(GObject *source, GAsyncResult *result, gpointer data) {
    Question *asked = data;
    GListModel *files = gtk_file_dialog_open_multiple_finish(GTK_FILE_DIALOG(source), result, NULL);
    for (guint i = 0; files && i < g_list_model_get_n_items(files); ++i) {
        GFile *file = g_list_model_get_item(files, i);
        char *path = g_file_get_path(file);
        if (path) { add_file(asked->w, path, asked->kind); keep_folder(&asked->w->folder, path); }
        g_free(path);
        g_object_unref(file);
    }
    g_clear_object(&files);
    asked->w->asking = FALSE;
    g_free(asked);
}
static void on_one_file(GObject *source, GAsyncResult *result, gpointer data) {
    Question *asked = data;
    GFile *file = gtk_file_dialog_open_finish(GTK_FILE_DIALOG(source), result, NULL);
    char *path = file ? g_file_get_path(file) : NULL;
    if (path) { add_file(asked->w, path, asked->kind); keep_folder(&asked->w->folder, path); }
    g_free(path);
    g_clear_object(&file);
    asked->w->asking = FALSE;
    g_free(asked);
}
static const char *const font_endings[] = {"ttf", "otf", "ttc", "otc", "woff", "woff2", NULL};
static void ask_file(OTWindow *w, const char *title, GtkFileFilter *usual, int32_t kind) {
    if (w->asking) return;
    w->asking = TRUE;
    Question *asked = g_new0(Question, 1);
    *asked = (Question){.w = w, .kind = kind};
    GtkFileDialog *dialog = gtk_file_dialog_new();
    gtk_file_dialog_set_title(dialog, title);
    use_folder(dialog, &w->folder);
    if (usual) use_filter(dialog, usual);
    if (kind == 0) gtk_file_dialog_open_multiple(dialog, GTK_WINDOW(w->window), NULL, on_files, asked);
    else gtk_file_dialog_open(dialog, GTK_WINDOW(w->window), NULL, on_one_file, asked);
    g_object_unref(dialog);
}
static void open_fonts(OTWindow *w) { ask_file(w, "Add Fonts", filter("Fonts", font_endings, NULL), 0); }
static void insert_image(OTWindow *w) { ask_file(w, "Insert Image", filter("PNG images", (const char *const[]){"png", NULL}, "image/png"), 3); }
static void export_to(OTWindow *w, const char *path) { g_free(w->exported); w->exported = g_strdup(path); keep_folder(&w->folder, path); w->events |= OT_EXPORT; }
static void question_free(Question *asked) { asked->w->asking = FALSE; g_free(asked->path); g_free(asked); }
static void on_replace(GObject *source, GAsyncResult *result, gpointer data) {
    Question *asked = data;
    if (gtk_alert_dialog_choose_finish(GTK_ALERT_DIALOG(source), result, NULL) == 1) export_to(asked->w, asked->path);
    question_free(asked);
}
static void on_save(GObject *source, GAsyncResult *result, gpointer data) {
    Question *asked = data;
    GFile *file = gtk_file_dialog_save_finish(GTK_FILE_DIALOG(source), result, NULL);
    char *path = file ? g_file_get_path(file) : NULL;
    g_clear_object(&file);
    if (path) {
        const char *dot = strrchr(path, '.');
        static const char *const known[] = {"png", "svg", "pdf"};
        gboolean fits = FALSE;
        for (guint i = 0; dot && i < G_N_ELEMENTS(known); ++i) fits |= !g_ascii_strcasecmp(dot + 1, known[i]);
        asked->path = fits ? g_strdup(path) : g_strdup_printf("%s.%s", path, asked->ending);
        g_free(path);
        if (!fits && g_file_test(asked->path, G_FILE_TEST_EXISTS)) {
            /* The overwrite check ran before the extension was added. */
            char *base = g_path_get_basename(asked->path);
            GtkAlertDialog *alert = gtk_alert_dialog_new("Replace “%s”?", base);
            gtk_alert_dialog_set_detail(alert, "A file with this name already exists.");
            gtk_alert_dialog_set_buttons(alert, (const char *const[]){"Cancel", "Replace", NULL});
            gtk_alert_dialog_set_cancel_button(alert, 0);
            gtk_alert_dialog_set_default_button(alert, 1);
            gtk_alert_dialog_choose(alert, GTK_WINDOW(asked->w->window), NULL, on_replace, asked);
            g_object_unref(alert);
            g_free(base);
            return;
        }
        export_to(asked->w, asked->path);
    }
    question_free(asked);
}
static void show_export(OTWindow *w, int32_t format) {
    static const char *const endings[] = {"png", "svg", "pdf"};
    static const char *const kinds[] = {"PNG images", "SVG drawings", "PDF documents"};
    if (w->asking) return;
    w->asking = TRUE;
    Question *asked = g_new0(Question, 1);
    *asked = (Question){.w = w, .ending = endings[format]};
    char *name = g_strdup_printf("Text.%s", endings[format]);
    GtkFileDialog *dialog = gtk_file_dialog_new();
    gtk_file_dialog_set_title(dialog, "Export");
    gtk_file_dialog_set_accept_label(dialog, "Export");
    gtk_file_dialog_set_initial_name(dialog, name);
    use_folder(dialog, &w->folder);
    use_filter(dialog, filter(kinds[format], (const char *const[]){endings[format], NULL}, NULL));
    gtk_file_dialog_save(dialog, GTK_WINDOW(w->window), NULL, on_save, asked);
    g_object_unref(dialog);
    g_free(name);
}
static gboolean on_drop(GtkDropTarget *target, const GValue *value, double x, double y, gpointer data) {
    (void)target; (void)x; (void)y;
    gboolean taken = FALSE;
    for (GSList *file = g_value_get_boxed(value); file; file = file->next) {
        char *path = g_file_get_path(file->data);
        const char *dot = path ? strrchr(path, '.') : NULL;
        char *ending = g_ascii_strdown(dot ? dot + 1 : "", -1);
        if (path && g_strv_contains(font_endings, ending)) { add_file(data, path, 0); taken = TRUE; }
        g_free(ending);
        g_free(path);
    }
    return taken;
}

static void on_change(GtkWidget *control, gpointer data) { (void)control; changed(data); }
static void on_choice(GObject *menu, GParamSpec *spec, gpointer data) { (void)menu; (void)spec; changed(data); }
static void show_size(OTWindow *w) {
    char *text = g_strdup_printf("%.0f px", round(value_of(w->size)));
    gtk_label_set_text(GTK_LABEL(w->size_value), text);
    g_free(text);
}
static void on_size(GtkRange *slider, gpointer data) { (void)slider; show_size(data); changed(data); }
static void press_style(OTWindow *w, int which) { w->pressed |= 1 << which; w->events |= OT_STYLE | OT_CHANGED; }
static void on_style(GtkButton *button, gpointer data) { if (!quiet) press_style(data, tag_of(button)); }
static void change_character(OTWindow *w, GtkWidget *control) {
    if (control == w->line_style || control == w->line_colored) turn(w->styles[2], TRUE);
    w->pressed |= tag_of(control);
    w->events |= OT_STYLE | OT_CHANGED;
}
static void on_character(GtkWidget *control, gpointer data) { if (!quiet) change_character(data, control); }
static void on_character_choice(GObject *menu, GParamSpec *spec, gpointer data) { (void)spec; if (!quiet) change_character(data, GTK_WIDGET(menu)); }
static void on_ink(GObject *well, GParamSpec *spec, gpointer data) {
    (void)spec;
    OTWindow *w = data;
    if (quiet) return;
    GtkWidget *own = GTK_WIDGET(well) == w->colors[OT_UNDERLINE_COLOR] ? w->line_colored : w->emphasis_colored;
    turn(own, TRUE);
    change_character(w, own);
}
static void on_clear_styles(GtkButton *button, gpointer data) {
    (void)button;
    OTWindow *w = data;
    for (int i = 0; i < 4; ++i) turn(w->styles[i], FALSE);
    GtkWidget *menus[] = {w->line_style, w->raise, w->emphasis, w->digits}, *boxes[] = {w->line_colored, w->emphasis_open, w->emphasis_colored, w->combine};
    for (int i = 0; i < 4; ++i) { choose(menus[i], 0); turn(boxes[i], FALSE); }
    w->pressed = OT_STYLE_BITS;
    w->events |= OT_STYLE | OT_CHANGED;
}
static void read_stops(OTWindow *w) {
    g_array_set_size(w->stops, 0);
    gboolean good = TRUE;
    double last = 0;
    char **parts = g_strsplit_set(gtk_editable_get_text(GTK_EDITABLE(w->tab_stops)), ", ;", -1);
    for (char **part = parts; *part && good; ++part) {
        if (!**part) continue;
        char *rest;
        double at = g_ascii_strtod(*part, &rest);
        good = !*rest && at > last && at <= 10000 && w->stops->len < 64;
        last = at;
        if (good) g_array_append_val(w->stops, at);
    }
    g_strfreev(parts);
    if (good) gtk_widget_remove_css_class(w->tab_stops, "error"); else gtk_widget_add_css_class(w->tab_stops, "error");
    if (!good) g_array_set_size(w->stops, 0);
}
static void on_stops(GtkEditable *field, gpointer data) { (void)field; read_stops(data); changed(data); }
static void on_hyphens(GObject *menu, GParamSpec *spec, gpointer data) {
    (void)spec;
    OTWindow *w = data;
    if (quiet) return;
    int32_t last = item_count(GTK_WIDGET(menu)) - 1;
    if (chosen(GTK_WIDGET(menu)) == last) {
        choose(GTK_WIDGET(menu), last - 1);
        ask_file(w, "Choose Hyphenation Patterns", NULL, 2);
    }
    changed(w);
}
static void move_spacing(OTWindow *w, GtkWidget *slider) {
    double value = round(value_of(slider) * 2) / 2;
    set_value(slider, value);
    char *text = tag_of(slider) == 5 && value == 0 ? g_strdup("Auto") : g_strdup_printf("%.1f px", value == 0 ? 0 : value);
    set_readout(slider, text);
    g_free(text);
    w->events |= OT_CHANGED;
}
static void on_spacing(GtkRange *slider, gpointer data) { if (!quiet) move_spacing(data, GTK_WIDGET(slider)); }
static void on_reset_paragraph(GtkButton *button, gpointer data) {
    (void)button;
    OTWindow *w = data;
    ++quiet;
    gtk_editable_set_text(GTK_EDITABLE(w->tab_stops), "");
    --quiet;
    read_stops(w);
    GtkWidget *menus[] = {w->overflow, w->hyphens, w->line_limit, w->line_breaks, w->punctuation, w->direction2};
    for (guint i = 0; i < G_N_ELEMENTS(menus); ++i) choose(menus[i], 0);
    for (int i = 0; i < 6; ++i) { set_value(w->spacing[i], 0); move_spacing(w, w->spacing[i]); }
    turn(w->autospace, FALSE);
    turn(w->ruby, FALSE);
    if (item_count(w->palette)) choose(w->palette, 0);
    w->events |= OT_CHANGED;
}
static void change_effects(OTWindow *w) {
    int32_t fill = chosen(w->fill), shape = chosen(w->shape), mode = chosen(w->highlight_mode);
    gboolean lit = value_of(w->highlight) > 0, boxed = chosen(w->box) > 0;
    gtk_widget_set_sensitive(w->colors[OT_FILL_COLOR], fill > 0);
    gtk_widget_set_sensitive(w->colors[OT_SECOND_COLOR], fill >= 2);
    gtk_widget_set_sensitive(w->effects[OT_ANGLE], fill >= 2);
    gtk_widget_set_visible(w->colors[OT_MIDDLE_COLOR], fill == 3);
    gtk_widget_set_sensitive(w->highlight_mode, lit);
    gtk_widget_set_sensitive(w->colors[OT_HIGHLIGHT_COLOR], lit && mode < 2);
    gtk_widget_set_sensitive(w->effects[OT_PATH_SIZE], shape > 0 && shape < 4);
    gtk_widget_set_sensitive(w->path_field, shape == 4);
    if (shape != 4) gtk_widget_set_visible(w->path_note, FALSE);
    gtk_widget_set_sensitive(w->colors[OT_BOX_COLOR], boxed);
    gtk_widget_set_sensitive(w->effects[OT_PADDING], boxed);
    gtk_widget_set_sensitive(w->effects[OT_RADIUS], boxed);
    w->events |= OT_CHANGED;
}
static void on_effects(GObject *control, GParamSpec *spec, gpointer data) { (void)control; (void)spec; if (!quiet) change_effects(data); }
static void show_effect(GtkWidget *slider) {
    int which = tag_of(slider);
    gboolean half = which == OT_OUTLINE;
    double value = half ? round(value_of(slider) * 2) / 2 : round(value_of(slider));
    if (value == 0) value = 0;
    set_value(slider, value);
    gboolean off = value == 0 && (half || which == OT_SHADOW || which == OT_GLOW || which == OT_BLUR);
    char *text = which == OT_IMAGE_HEIGHT && value == 0 ? g_strdup("As text") : off ? g_strdup("Off")
        : which == OT_ANGLE || which == OT_ROTATE ? g_strdup_printf("%.0f°", value) : g_strdup_printf(half ? "%.1f px" : "%.0f px", value);
    set_readout(slider, text);
    g_free(text);
}
static void on_effect(GtkRange *slider, gpointer data) { if (!quiet) { show_effect(GTK_WIDGET(slider)); change_effects(data); } }
static void show_highlight(GtkWidget *slider) {
    double value = round(value_of(slider));
    set_value(slider, value);
    char *text = value > 0 ? g_strdup_printf("%.0f%%", value) : g_strdup("Off");
    set_readout(slider, text);
    g_free(text);
}
static void on_highlight(GtkRange *slider, gpointer data) { if (!quiet) { show_highlight(GTK_WIDGET(slider)); change_effects(data); } }
static void reset_effects(OTWindow *w) {
    static const double values[OT_EFFECT_COUNT] = {[OT_ANGLE] = 90, [OT_SHADOW_BLUR] = 4, [OT_PADDING] = 12, [OT_RADIUS] = 8};
    static const uint32_t inks[OT_COLOR_COUNT] = {0xffc23cff, 0xff4060ff, 0x2060c0ff, 0x000000a0, 0x40a0ffff, 0x4080ff50,
        [OT_MIDDLE_COLOR] = 0xff8a30ff, [OT_HIGHLIGHT_COLOR] = 0xf08214ff, [OT_UNDERLINE_COLOR] = 0xd03030ff, [OT_EMPHASIS_COLOR] = 0xd03030ff};
    choose(w->fill, 0);
    choose(w->box, 0);
    choose(w->highlight_mode, 0);
    for (int i = 0; i < OT_COLOR_COUNT; ++i) set_color(w->colors[i], inks[i]);
    set_value(w->highlight, 0);
    show_highlight(w->highlight);
    /* OT_ROTATE and later controls belong to other panels. */
    for (int i = 0; i < OT_ROTATE; ++i) { set_value(w->effects[i], values[i]); show_effect(w->effects[i]); }
    change_effects(w);
}
static void on_reset_effects(GtkButton *button, gpointer data) { (void)button; reset_effects(data); }
static void reset_shape(OTWindow *w) {
    choose(w->shape, 0);
    set_value(w->effects[OT_ROTATE], 0);
    set_value(w->effects[OT_PATH_SIZE], 400);
    show_effect(w->effects[OT_ROTATE]);
    show_effect(w->effects[OT_PATH_SIZE]);
    change_effects(w);
}
static void on_reset_shape(GtkButton *button, gpointer data) { (void)button; reset_shape(data); }
static void on_face(GObject *menu, GParamSpec *spec, gpointer data) { (void)menu; (void)spec; if (!quiet) ((OTWindow *)data)->events |= OT_FACE | OT_CHANGED; }
static void on_preferred(GObject *menu, GParamSpec *spec, gpointer data) {
    if (quiet) return;
    choose(((OTWindow *)data)->faces, chosen(GTK_WIDGET(menu)));
    on_face(menu, spec, data);
}
static void on_preset(GObject *menu, GParamSpec *spec, gpointer data) { (void)menu; (void)spec; if (!quiet) ((OTWindow *)data)->events |= OT_PRESET | OT_CHANGED; }
static void show_axis(GtkWidget *slider) {
    char *text = g_strdup_printf("%.5g", value_of(slider));
    set_readout(slider, text);
    g_free(text);
}
static void on_axis(GtkRange *slider, gpointer data) {
    OTWindow *w = data;
    if (quiet) return;
    show_axis(GTK_WIDGET(slider));
    choose(w->presets, 0);
    w->events |= OT_AXES | OT_CHANGED;
}
static void on_apply_feature(GtkWidget *control, gpointer data) { (void)control; ((OTWindow *)data)->events |= OT_FEATURE | OT_CHANGED; }
static const char *const feature_help = "Use 1 to turn a feature on or 0 to turn it off.";
static void on_feature(GObject *menu, GParamSpec *spec, gpointer data) {
    (void)spec;
    OTWindow *w = data;
    if (quiet) return;
    int32_t item = chosen(GTK_WIDGET(menu));
    choose(GTK_WIDGET(menu), 0);
    if (item < 1 || (guint)item > w->features->len) return;
    const OTFeature *picked = &g_array_index(w->features, OTFeature, item - 1);
    char *text = g_strdup_printf(picked->required ? "The font needs “%s”, so it stays on." : "%s=1", picked->tag);
    if (picked->required) gtk_label_set_text(GTK_LABEL(w->status), text);
    else {
        gtk_editable_set_text(GTK_EDITABLE(w->feature), text);
        gtk_label_set_text(GTK_LABEL(w->status), feature_help);
    }
    g_free(text);
}
static void edit_language(OTWindow *w) {
    const char *now = gtk_editable_get_text(GTK_EDITABLE(w->language));
    if (!strcmp(now, w->shown_language ? w->shown_language : "")) return;
    g_free(w->shown_language);
    w->shown_language = g_strdup(now);
    w->language_edited = TRUE;
    w->events |= OT_CHANGED;
}
static void on_language(GtkEntry *field, gpointer data) { (void)field; edit_language(data); }
static void on_language_left(GtkEventControllerFocus *controller, gpointer data) { (void)controller; edit_language(data); }

static const GdkRGBA accent = {0.21f, 0.52f, 0.89f, 1};
static void use_color(cairo_t *c, const GdkRGBA *color, double alpha) { cairo_set_source_rgba(c, color->red, color->green, color->blue, color->alpha * alpha); }
static void draw_origins(OTWindow *w, cairo_t *c, double width, double height, const GdkRGBA *ink, gboolean dark) {
    PangoLayout *layout = gtk_widget_create_pango_layout(w->preview, NULL);
    PangoFontDescription *font = pango_font_description_from_string("Sans");
    pango_font_description_set_absolute_size(font, 11 * PANGO_SCALE);
    pango_layout_set_font_description(layout, font);
    pango_font_description_free(font);
    GArray *taken = g_array_new(FALSE, FALSE, sizeof(graphene_rect_t));
    for (guint i = 0; i < w->marks->len; ++i) {
        const OTMark *mark = g_ptr_array_index(w->marks, i);
        cairo_set_source_rgba(c, 1, 0.55, 0.1, 0.9);
        cairo_arc(c, mark->x, mark->y, 2, 0, 2 * G_PI);
        cairo_fill(c);
        int across, down;
        pango_layout_set_text(layout, mark->label, -1);
        pango_layout_get_pixel_size(layout, &across, &down);
        for (int line = 0; line < 4; ++line) {
            double x = mark->x + 2, y = mark->y + 6 + line * down;
            if (x < 0 || y < 0 || x + across > width || y + down > height) continue;
            graphene_rect_t box = GRAPHENE_RECT_INIT((float)x - 3, (float)y, (float)across + 6, (float)down);
            gboolean clear = TRUE;
            for (guint j = 0; j < taken->len && clear; ++j) {
                const graphene_rect_t *other = &g_array_index(taken, graphene_rect_t, j);
                clear = box.origin.x + box.size.width <= other->origin.x + 3 || other->origin.x + other->size.width - 3 <= box.origin.x ||
                    box.origin.y + box.size.height <= other->origin.y || other->origin.y + other->size.height <= box.origin.y;
            }
            if (!clear) continue;
            g_array_append_val(taken, box);
            double paper = dark ? 0.16 : 1;
            cairo_set_source_rgba(c, paper, paper, paper, 0.75);
            cairo_rectangle(c, x, y, across, down);
            cairo_fill(c);
            use_color(c, ink, 0.65);
            cairo_move_to(c, x, y);
            pango_cairo_show_layout(c, layout);
            break;
        }
    }
    g_array_free(taken, TRUE);
    g_object_unref(layout);
}
static void draw_preview(GtkDrawingArea *area, cairo_t *c, int width, int height, gpointer data) {
    OTWindow *w = data;
    GdkRGBA ink;
    gtk_widget_get_color(GTK_WIDGET(area), &ink);
    /* Unstyled text inherits the theme color, so a theme change invalidates the preview. */
    if (packed(&ink) != w->ink) { w->ink = packed(&ink); w->events |= OT_CHANGED; }
    if (w->bitmap) {
        cairo_save(c);
        cairo_scale(c, w->bitmap_width / cairo_image_surface_get_width(w->bitmap), w->bitmap_height / cairo_image_surface_get_height(w->bitmap));
        cairo_set_source_surface(c, w->bitmap, 0, 0);
        /* Text fitted to the pixel grid has one pixel per point. Show those pixels as they are. */
        cairo_pattern_set_filter(cairo_get_source(c), chosen(w->hinting) > 0 ? CAIRO_FILTER_NEAREST : CAIRO_FILTER_GOOD);
        cairo_paint(c);
        cairo_restore(c);
    }
    if (gtk_text_buffer_get_char_count(w->text) == 0 || (chosen(w->shape) > 0 && !ot_writing_mode(w))) return;
    cairo_translate(c, width / 2.0, height / 2.0);
    cairo_rotate(c, value_of(w->effects[OT_ROTATE]) * G_PI / 180);
    cairo_translate(c, -width / 2.0, -height / 2.0);
    if (is_on(w->origins)) draw_origins(w, c, width, height, &ink, is_dark(GTK_WIDGET(area)));
    if (!is_on(w->overlays)) return;
    use_color(c, &accent, 0.25);
    for (guint i = 0; i < w->selection->len; ++i) {
        const graphene_rect_t *box = &g_array_index(w->selection, graphene_rect_t, i);
        cairo_rectangle(c, box->origin.x, box->origin.y, box->size.width, box->size.height);
        cairo_fill(c);
    }
    use_color(c, &accent, 1);
    cairo_rectangle(c, w->caret.origin.x, w->caret.origin.y, w->caret.size.width, w->caret.size.height);
    cairo_fill(c);
}
static void on_resize(GtkDrawingArea *area, int width, int height, gpointer data) { (void)area; (void)width; (void)height; ((OTWindow *)data)->events |= OT_CHANGED; }
static void on_scale(GObject *surface, GParamSpec *spec, gpointer data) { (void)surface; (void)spec; ((OTWindow *)data)->events |= OT_CHANGED; }
static void add_input(OTWindow *w, int32_t flags, double x, double y) {
    OTInput *last = g_queue_peek_tail(&w->input_events);
    if (flags == OT_DRAG && last && last->flags == OT_DRAG) { last->x = x; last->y = y; return; }
    OTInput *input = g_new(OTInput, 1);
    *input = (OTInput){flags, x, y};
    g_queue_push_tail(&w->input_events, input);
}
static void on_drag_begin(GtkGestureDrag *drag, double x, double y, gpointer data) {
    (void)drag;
    OTWindow *w = data;
    gtk_widget_grab_focus(w->preview);
    add_input(w, OT_CLICK, x, y);
}
static void on_drag(GtkGestureDrag *drag, double dx, double dy, gpointer data) {
    double x, y;
    if (gtk_gesture_drag_get_start_point(drag, &x, &y)) add_input(data, OT_DRAG, x + dx, y + dy);
}
static gboolean on_scroll(GtkEventControllerScroll *scroll, double dx, double dy, gpointer data) {
    OTWindow *w = data;
    double step = gtk_event_controller_scroll_get_unit(scroll) == GDK_SCROLL_UNIT_WHEEL ? 48 : 1;
    int32_t mode = ot_writing_mode(w);
    /* Later columns are on the left in the first vertical mode, and on the right in the second. */
    w->scroll += (mode && fabs(dx) > fabs(dy) ? dx * (mode == 1 ? -1 : 1) : dy) * step;
    w->events |= OT_CHANGED;
    return TRUE;
}
static gboolean on_preview_key(GtkEventControllerKey *keys, guint key, guint code, GdkModifierType state, gpointer data) {
    (void)code;
    OTWindow *w = data;
    if (state & (GDK_CONTROL_MASK | GDK_ALT_MASK)) return FALSE;
    int32_t arrow = key == GDK_KEY_Left || key == GDK_KEY_KP_Left ? OT_LEFT : key == GDK_KEY_Right || key == GDK_KEY_KP_Right ? OT_RIGHT :
        key == GDK_KEY_Up || key == GDK_KEY_KP_Up ? OT_UP : key == GDK_KEY_Down || key == GDK_KEY_KP_Down ? OT_DOWN : 0;
    if (arrow) { add_input(w, arrow | (state & GDK_SHIFT_MASK ? OT_EXTEND : 0), w->pointer_x, w->pointer_y); return TRUE; }
    gboolean types = (gdk_keyval_to_unicode(key) >= 32 && key != GDK_KEY_Escape) || key == GDK_KEY_BackSpace || key == GDK_KEY_Delete || key == GDK_KEY_Return || key == GDK_KEY_KP_Enter ||
        (key >= GDK_KEY_dead_grave && key <= GDK_KEY_dead_greek) || key == GDK_KEY_Multi_key;
    if (!types || is_on(w->ruby)) return FALSE;
    gtk_widget_grab_focus(w->input);
    G_GNUC_BEGIN_IGNORE_DEPRECATIONS
    return gtk_event_controller_key_forward(keys, w->input);
    G_GNUC_END_IGNORE_DEPRECATIONS
}

static void grow(OTWindow *w, int by) {
    if (gtk_window_is_maximized(GTK_WINDOW(w->window)) || gtk_window_is_fullscreen(GTK_WINDOW(w->window)) || !gtk_widget_get_mapped(w->window)) return;
    GdkSurface *surface = gtk_native_get_surface(GTK_NATIVE(w->window));
    GdkMonitor *monitor = gdk_display_get_monitor_at_surface(gtk_widget_get_display(w->window), surface);
    GdkRectangle area = {0};
    if (monitor) gdk_monitor_get_geometry(monitor, &area);
    int width, height;
    gtk_window_get_default_size(GTK_WINDOW(w->window), &width, &height);
    if (width <= 0 || height <= 0) return;
    if (width + by <= area.width) gtk_window_set_default_size(GTK_WINDOW(w->window), width + by, height);
}
static void close_panel(OTWindow *w) {
    if (w->panel < 0) return;
    turn(w->openers[w->panel], FALSE);
    w->panel = -1;
    if (!w->focus || gtk_widget_is_ancestor(w->focus, w->side)) gtk_widget_grab_focus(w->input);
    gtk_widget_set_visible(w->side, FALSE);
    if (g_object_get_data(G_OBJECT(w->side), "grown")) grow(w, -PANEL_WIDTH);
}
static void show_panel(OTWindow *w, int which) {
    static const char *const titles[] = {"Typography", "Characters", "Paragraph", "Shape", "Effects"};
    if (w->panel == which) return;
    if (w->panel >= 0) turn(w->openers[w->panel], FALSE);
    else {
        int before, after, height;
        gtk_window_get_default_size(GTK_WINDOW(w->window), &before, &height);
        grow(w, PANEL_WIDTH);
        gtk_window_get_default_size(GTK_WINDOW(w->window), &after, &height);
        g_object_set_data(G_OBJECT(w->side), "grown", GINT_TO_POINTER(after > before));
    }
    w->panel = which;
    turn(w->openers[which], TRUE);
    gtk_label_set_text(GTK_LABEL(w->panel_title), titles[which]);
    gtk_stack_set_visible_child_name(GTK_STACK(w->panels), titles[which]);
    gtk_widget_set_visible(w->side, TRUE);
    if (which == PANEL_TYPE && w->caret_face >= 0 && w->caret_face != chosen(w->faces)) { choose(w->faces, w->caret_face); w->events |= OT_FACE | OT_CHANGED; }
}
static void on_opener(GtkToggleButton *button, gpointer data) { if (!quiet) { if (is_on(GTK_WIDGET(button))) show_panel(data, tag_of(button)); else close_panel(data); } }
static void on_close_panel(GtkButton *button, gpointer data) { (void)button; close_panel(data); }

enum { DO_ADD_FONTS, DO_EXPORT_PNG, DO_EXPORT_SVG, DO_EXPORT_PDF, DO_CLOSE, DO_QUIT, DO_UNDO, DO_REDO, DO_CUT, DO_COPY, DO_PASTE, DO_IMAGE, DO_SELECT_ALL,
    DO_BOLD, DO_ITALIC, DO_UNDERLINE, DO_STRIKETHROUGH, DO_BIGGER, DO_SMALLER, DO_TYPE, DO_CHARACTERS, DO_PARAGRAPH, DO_SHAPE, DO_EFFECTS, DO_COUNT };
static const struct { int menu; const char *title; guint key; GdkModifierType held; } commands[DO_COUNT] = {
    {0, "Add Fonts…", GDK_KEY_o, GDK_CONTROL_MASK}, {1, "Export PNG…", GDK_KEY_e, GDK_CONTROL_MASK}, {1, "Export SVG…", 0, 0}, {1, "Export PDF…", 0, 0},
    {2, "Close Window", GDK_KEY_w, GDK_CONTROL_MASK}, {2, "Quit", GDK_KEY_q, GDK_CONTROL_MASK},
    {10, "Undo", GDK_KEY_z, GDK_CONTROL_MASK}, {10, "Redo", GDK_KEY_z, GDK_CONTROL_MASK | GDK_SHIFT_MASK},
    {11, "Cut", GDK_KEY_x, GDK_CONTROL_MASK}, {11, "Copy", GDK_KEY_c, GDK_CONTROL_MASK}, {11, "Paste", GDK_KEY_v, GDK_CONTROL_MASK},
    {11, "Insert Image…", GDK_KEY_i, GDK_CONTROL_MASK | GDK_SHIFT_MASK}, {11, "Select All", GDK_KEY_a, GDK_CONTROL_MASK},
    {20, "Bold", GDK_KEY_b, GDK_CONTROL_MASK}, {20, "Italic", GDK_KEY_i, GDK_CONTROL_MASK}, {20, "Underline", GDK_KEY_u, GDK_CONTROL_MASK},
    {20, "Strikethrough", GDK_KEY_x, GDK_CONTROL_MASK | GDK_SHIFT_MASK},
    {21, "Bigger", GDK_KEY_plus, GDK_CONTROL_MASK}, {21, "Smaller", GDK_KEY_minus, GDK_CONTROL_MASK},
    {22, "Typography", GDK_KEY_t, GDK_CONTROL_MASK | GDK_SHIFT_MASK}, {22, "Characters", GDK_KEY_c, GDK_CONTROL_MASK | GDK_SHIFT_MASK},
    {22, "Paragraph", GDK_KEY_p, GDK_CONTROL_MASK | GDK_SHIFT_MASK}, {22, "Shape", GDK_KEY_s, GDK_CONTROL_MASK | GDK_SHIFT_MASK},
    {22, "Effects", GDK_KEY_f, GDK_CONTROL_MASK | GDK_SHIFT_MASK}};
/* The preview shares its selection with the text field. */
static void edit(OTWindow *w, const char *action) {
    GtkWidget *field = w->focus && (GTK_IS_TEXT(w->focus) || GTK_IS_TEXT_VIEW(w->focus)) ? w->focus : w->input;
    gtk_widget_activate_action(field, action, NULL);
}
static void perform(OTWindow *w, int which) {
    switch (which) {
        case DO_ADD_FONTS: open_fonts(w); break;
        case DO_EXPORT_PNG: case DO_EXPORT_SVG: case DO_EXPORT_PDF: show_export(w, which - DO_EXPORT_PNG); break;
        case DO_CLOSE: case DO_QUIT: w->events |= OT_QUIT; break;
        case DO_UNDO: edit(w, "text.undo"); break;
        case DO_REDO: edit(w, "text.redo"); break;
        case DO_CUT: edit(w, "clipboard.cut"); break;
        case DO_COPY: edit(w, "clipboard.copy"); break;
        case DO_PASTE: edit(w, "clipboard.paste"); break;
        case DO_IMAGE: insert_image(w); break;
        case DO_SELECT_ALL: edit(w, "selection.select-all"); break;
        case DO_BOLD: case DO_ITALIC: case DO_UNDERLINE: case DO_STRIKETHROUGH: {
            GtkWidget *button = w->styles[which - DO_BOLD];
            turn(button, !is_on(button));
            press_style(w, which - DO_BOLD);
            break;
        }
        case DO_BIGGER: case DO_SMALLER: gtk_range_set_value(GTK_RANGE(w->size), round(value_of(w->size)) + (which == DO_BIGGER ? 4 : -4)); break;
        default: if (which >= DO_TYPE && which < DO_COUNT) { if (w->panel == which - DO_TYPE) close_panel(w); else show_panel(w, which - DO_TYPE); }
    }
}
static void on_action(GSimpleAction *action, GVariant *which, gpointer data) { (void)action; perform(data, g_variant_get_int32(which)); }
static gboolean on_window_key(GtkEventControllerKey *keys, guint pressed, guint code, GdkModifierType state, gpointer data) {
    (void)code;
    OTWindow *w = data;
    GdkEvent *event = gtk_event_controller_get_current_event(GTK_EVENT_CONTROLLER(keys));
    if (pressed == GDK_KEY_Escape && !(state & held_keys) && w->panel >= 0 && w->focus && gtk_widget_is_ancestor(w->focus, w->side) &&
        !gtk_widget_get_ancestor(gtk_window_get_focus(GTK_WINDOW(w->window)), GTK_TYPE_POPOVER)) { close_panel(w); return TRUE; }
    if (!(state & GDK_CONTROL_MASK)) return FALSE;
    int which = -1;
    /* Plus and minus may need Shift, or be on the number keys. */
    if (!(state & GDK_ALT_MASK)) which = pressed == GDK_KEY_plus || pressed == GDK_KEY_equal || pressed == GDK_KEY_KP_Add ? DO_BIGGER :
        pressed == GDK_KEY_minus || pressed == GDK_KEY_underscore || pressed == GDK_KEY_KP_Subtract ? DO_SMALLER :
        gdk_keyval_to_lower(pressed) == GDK_KEY_y && !(state & GDK_SHIFT_MASK) ? DO_REDO : -1;
    for (int i = 0; i < DO_COUNT && which < 0; ++i) if (commands[i].key && is_key(event, pressed, state, commands[i].key, commands[i].held)) which = i;
    if (which < 0) return FALSE;
    perform(w, which);
    return TRUE;
}
static gboolean on_close(GtkWindow *window, gpointer data) { (void)window; ((OTWindow *)data)->events |= OT_QUIT; return TRUE; }

static GtkWidget *label(const char *text) {
    GtkWidget *made = gtk_label_new(text);
    gtk_label_set_xalign(GTK_LABEL(made), 0);
    return made;
}
static GtkWidget *heading(const char *text) { GtkWidget *made = label(text); gtk_widget_add_css_class(made, "ot-heading"); return made; }
static GtkWidget *caption(const char *text) { GtkWidget *made = label(text); gtk_widget_add_css_class(made, "ot-caption"); return made; }
static GtkWidget *value_label(const char *text) {
    GtkWidget *made = gtk_label_new(text);
    gtk_label_set_xalign(GTK_LABEL(made), 1);
    gtk_label_set_ellipsize(GTK_LABEL(made), PANGO_ELLIPSIZE_END);
    gtk_widget_set_hexpand(made, TRUE);
    gtk_widget_add_css_class(made, "ot-value");
    return made;
}
static GtkWidget *space(void) { GtkWidget *made = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0); gtk_widget_set_hexpand(made, TRUE); return made; }
static GtkWidget *separator(void) { return gtk_separator_new(GTK_ORIENTATION_HORIZONTAL); }
static GtkWidget *row_of(GtkWidget *const *parts) {
    GtkWidget *made = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    for (; *parts; ++parts) { gtk_widget_set_valign(*parts, GTK_ALIGN_CENTER); gtk_box_append(GTK_BOX(made), *parts); }
    return made;
}
static GtkWidget *column_of(int spacing, GtkWidget *const *parts) {
    GtkWidget *made = gtk_box_new(GTK_ORIENTATION_VERTICAL, spacing);
    for (; *parts; ++parts) gtk_box_append(GTK_BOX(made), *parts);
    return made;
}
#define ROW(...) row_of((GtkWidget *const[]){__VA_ARGS__, NULL})
#define COLUMN(spacing, ...) column_of(spacing, (GtkWidget *const[]){__VA_ARGS__, NULL})
static GtkWidget *side_label(const char *text) { GtkWidget *made = label(text); gtk_widget_set_size_request(made, 76, -1); return made; }
static void on_item_setup(GtkSignalListItemFactory *factory, GtkListItem *item, gpointer data) {
    (void)factory; (void)data;
    GtkWidget *made = label("");
    gtk_label_set_ellipsize(GTK_LABEL(made), PANGO_ELLIPSIZE_END);
    gtk_list_item_set_child(item, made);
}
static void on_item_bind(GtkSignalListItemFactory *factory, GtkListItem *item, gpointer data) {
    (void)factory; (void)data;
    gtk_label_set_text(GTK_LABEL(gtk_list_item_get_child(item)), gtk_string_object_get_string(gtk_list_item_get_item(item)));
}
static GtkWidget *popup(OTWindow *w, const char *name, const char *help, void (*run)(GObject *, GParamSpec *, gpointer), const char *const *items) {
    GtkWidget *menu = gtk_drop_down_new_from_strings(items ? items : (const char *const[]){NULL});
    gtk_drop_down_set_list_factory(GTK_DROP_DOWN(menu), gtk_drop_down_get_factory(GTK_DROP_DOWN(menu)));
    GtkListItemFactory *shown = gtk_signal_list_item_factory_new();
    g_signal_connect(shown, "setup", G_CALLBACK(on_item_setup), NULL);
    g_signal_connect(shown, "bind", G_CALLBACK(on_item_bind), NULL);
    gtk_drop_down_set_factory(GTK_DROP_DOWN(menu), shown);
    g_object_unref(shown);
    gtk_widget_set_hexpand(menu, TRUE);
    name_control(menu, name);
    gtk_widget_set_tooltip_text(menu, help);
    g_signal_connect(menu, "notify::selected", G_CALLBACK(run), w);
    return menu;
}
#define ITEMS(...) (const char *const[]){__VA_ARGS__, NULL}
static GtkWidget *check(OTWindow *w, const char *title, const char *help, void (*run)(GtkWidget *, gpointer)) {
    GtkWidget *box = gtk_check_button_new_with_label(title);
    gtk_widget_set_tooltip_text(box, help);
    g_signal_connect(box, "toggled", G_CALLBACK(run), w);
    return box;
}
static GtkWidget *button(OTWindow *w, const char *title, const char *help, GCallback run) {
    GtkWidget *made = gtk_button_new_with_label(title);
    gtk_widget_set_tooltip_text(made, help);
    g_signal_connect(made, "clicked", run, w);
    return made;
}
static GtkWidget *slider(OTWindow *w, const char *name, const char *help, double low, double high, double value, double step, int readout, void (*run)(GtkRange *, gpointer)) {
    GtkWidget *made = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, low, high, step);
    gtk_scale_set_draw_value(GTK_SCALE(made), FALSE);
    gtk_range_set_round_digits(GTK_RANGE(made), -1);
    gtk_range_set_value(GTK_RANGE(made), value);
    gtk_widget_set_hexpand(made, TRUE);
    name_control(made, name);
    gtk_widget_set_tooltip_text(made, help);
    /* Let the panel scroll without changing the control under the pointer. */
    GListModel *controllers = gtk_widget_observe_controllers(made);
    for (guint i = 0; i < g_list_model_get_n_items(controllers); ++i) {
        GtkEventController *controller = g_list_model_get_item(controllers, i);
        if (GTK_IS_EVENT_CONTROLLER_SCROLL(controller)) gtk_event_controller_set_propagation_phase(controller, GTK_PHASE_NONE);
        g_object_unref(controller);
    }
    g_object_unref(controllers);
    GtkWidget *text = gtk_label_new("");
    gtk_label_set_xalign(GTK_LABEL(text), 1);
    gtk_widget_set_size_request(text, readout, -1);
    gtk_widget_add_css_class(text, "ot-value");
    g_object_set_data(G_OBJECT(made), "readout", text);
    g_signal_connect(made, "value-changed", G_CALLBACK(run), w);
    return made;
}
static GtkWidget *readout_of(GtkWidget *control) { return g_object_get_data(G_OBJECT(control), "readout"); }
static GtkWidget *entry(const char *name, const char *example, const char *help) {
    GtkWidget *made = gtk_entry_new();
    gtk_entry_set_placeholder_text(GTK_ENTRY(made), example);
    gtk_editable_set_width_chars(GTK_EDITABLE(made), 6);
    gtk_widget_set_hexpand(made, TRUE);
    gtk_widget_set_tooltip_text(made, help);
    name_control(made, name);
    return made;
}
static GtkWidget *effect_row(OTWindow *w, const char *title, int which, double low, double high, const char *help, int color) {
    GtkWidget *made = w->effects[which] = slider(w, title, help, low, high, 0, which == OT_OUTLINE ? 0.5 : 1, 58, on_effect);
    set_tag(made, which);
    GtkWidget *last = color < 0 ? gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0) : w->colors[color];
    gtk_widget_set_size_request(last, 44, -1);
    return ROW(side_label(title), made, readout_of(made), last);
}
static GtkWidget *last_button(OTWindow *w, const char *title, GCallback run) { return ROW(space(), button(w, title, NULL, run)); }

static void draw_alignment(GtkDrawingArea *area, cairo_t *c, int width, int height, gpointer data) {
    (void)data;
    GdkRGBA ink;
    gtk_widget_get_color(GTK_WIDGET(area), &ink);
    use_color(c, &ink, 1);
    cairo_set_line_width(c, 1.5);
    for (int i = 0; i < 4; ++i) {
        double length = i % 2 ? width * 0.6 : width, start = (width - length) * (tag_of(area) - 1) / 2, y = height / 2.0 + (i - 1.5) * 3.5;
        cairo_move_to(c, start, y);
        cairo_line_to(c, start + length, y);
    }
    cairo_stroke(c);
}
static void on_family(GtkListView *list, guint item, gpointer data) {
    OTWindow *w = data;
    GtkStringObject *family = g_list_model_get_item(G_LIST_MODEL(gtk_list_view_get_model(list)), item);
    if (!family) return;
    add_file(w, gtk_string_object_get_string(family), 1);
    g_object_unref(family);
    gtk_menu_button_popdown(GTK_MENU_BUTTON(w->add_font));
}
static void on_first_family(GtkSearchEntry *search, gpointer data) { (void)search; on_family(data, 0, g_object_get_data(data, "window")); }
/* Reading the names of all installed fonts takes a moment, so wait until the list opens. */
static void on_add_open(GtkWidget *popover, gpointer data) {
    (void)popover;
    OTWindow *w = data;
    if (g_list_model_get_n_items(G_LIST_MODEL(w->families))) return;
    int32_t length = ot_font_families(NULL, 0);
    if (length <= 0) return;
    char *names = g_malloc0((gsize)length + 1);
    if (ot_font_families((uint8_t *)names, length) == length) {
        char **list = g_strsplit(names, "\n", -1);
        for (char **name = list; *name; ++name) if (**name && **name != '.') gtk_string_list_append(w->families, *name);
        g_strfreev(list);
    }
    g_free(names);
}
static void on_font_files(GtkButton *made, gpointer data) { (void)made; gtk_menu_button_popdown(GTK_MENU_BUTTON(((OTWindow *)data)->add_font)); open_fonts(data); }
static GtkWidget *add_menu(OTWindow *w) {
    GtkWidget *files = button(w, "Font Files…", NULL, G_CALLBACK(on_font_files)), *search = gtk_search_entry_new();
    gtk_search_entry_set_placeholder_text(GTK_SEARCH_ENTRY(search), "Search installed fonts");
    name_control(search, "Search installed fonts");
    w->families = gtk_string_list_new(NULL);
    GtkStringFilter *wanted = gtk_string_filter_new(gtk_property_expression_new(GTK_TYPE_STRING_OBJECT, NULL, "string"));
    g_object_bind_property(search, "text", wanted, "search", G_BINDING_DEFAULT);
    GtkFilterListModel *found = gtk_filter_list_model_new(g_object_ref(G_LIST_MODEL(w->families)), GTK_FILTER(wanted));
    GtkSingleSelection *model = gtk_single_selection_new(G_LIST_MODEL(found));
    gtk_single_selection_set_autoselect(model, FALSE);
    gtk_single_selection_set_can_unselect(model, TRUE);
    GtkListItemFactory *factory = gtk_signal_list_item_factory_new();
    g_signal_connect(factory, "setup", G_CALLBACK(on_item_setup), NULL);
    g_signal_connect(factory, "bind", G_CALLBACK(on_item_bind), NULL);
    GtkWidget *list = gtk_list_view_new(GTK_SELECTION_MODEL(model), factory);
    gtk_list_view_set_single_click_activate(GTK_LIST_VIEW(list), TRUE);
    name_control(list, "Installed fonts");
    g_object_set_data(G_OBJECT(list), "window", w);
    g_signal_connect(list, "activate", G_CALLBACK(on_family), w);
    g_signal_connect(search, "activate", G_CALLBACK(on_first_family), list);
    GtkWidget *scroller = gtk_scrolled_window_new();
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroller), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroller), list);
    gtk_widget_set_size_request(scroller, 280, 300);
    GtkWidget *popover = gtk_popover_new();
    /* The first widget receives focus when the menu opens. */
    gtk_popover_set_child(GTK_POPOVER(popover), COLUMN(8, search, scroller, files));
    g_signal_connect(popover, "map", G_CALLBACK(on_add_open), w);
    GtkWidget *menu = w->add_font = gtk_menu_button_new();
    gtk_menu_button_set_label(GTK_MENU_BUTTON(menu), "Add");
    gtk_menu_button_set_has_frame(GTK_MENU_BUTTON(menu), FALSE);
    gtk_menu_button_set_popover(GTK_MENU_BUTTON(menu), popover);
    gtk_widget_set_tooltip_text(menu, "Add font files or installed fonts. You can also drop font files on the window.");
    name_control(menu, "Add a font");
    return menu;
}

static GtkWidget *make_workspace(OTWindow *w) {
    w->samples = popup(w, "Text sample", NULL, on_sample, ITEMS("Custom text"));
    gtk_widget_set_hexpand(w->samples, FALSE);
    gtk_widget_set_size_request(w->samples, 184, -1);
    GtkWidget *source = ROW(heading("Text"), space(), caption("Sample"), w->samples);
    w->input = gtk_text_view_new();
    w->text = gtk_text_view_get_buffer(GTK_TEXT_VIEW(w->input));
    gtk_text_view_set_wrap_mode(GTK_TEXT_VIEW(w->input), GTK_WRAP_WORD_CHAR);
    gtk_widget_add_css_class(w->input, "ot-input");
    name_control(w->input, "Text to preview");
    g_signal_connect(w->text, "insert-text", G_CALLBACK(on_insert), w);
    g_signal_connect(w->text, "delete-range", G_CALLBACK(on_delete), w);
    g_signal_connect(w->text, "changed", G_CALLBACK(on_text_changed), w);
    g_signal_connect(w->text, "mark-set", G_CALLBACK(on_mark), w);
    g_signal_connect(w->text, "notify::cursor-position", G_CALLBACK(on_cursor), w);
    g_signal_connect(w->input, "preedit-changed", G_CALLBACK(on_preedit), w);
    GtkWidget *scroller = gtk_scrolled_window_new(), *field = gtk_overlay_new();
    gtk_scrolled_window_set_has_frame(GTK_SCROLLED_WINDOW(scroller), TRUE);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroller), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroller), w->input);
    gtk_widget_set_size_request(scroller, -1, 84);
    w->hollow = label("Type or paste text to preview it");
    gtk_widget_add_css_class(w->hollow, "ot-hollow");
    gtk_widget_set_can_target(w->hollow, FALSE);
    gtk_widget_set_halign(w->hollow, GTK_ALIGN_START);
    gtk_widget_set_valign(w->hollow, GTK_ALIGN_START);
    gtk_overlay_set_child(GTK_OVERLAY(field), scroller);
    gtk_overlay_add_overlay(GTK_OVERLAY(field), w->hollow);
    w->summary = caption("");
    gtk_widget_set_tooltip_text(w->summary, "Line and glyph counts for the whole text, followed by the renderer.");
    w->preview = g_object_new(GTK_TYPE_DRAWING_AREA, "accessible-role", GTK_ACCESSIBLE_ROLE_IMG, "focusable", TRUE, "hexpand", TRUE, "vexpand", TRUE, NULL);
    gtk_widget_add_css_class(w->preview, "view");
    gtk_widget_add_css_class(w->preview, "ot-paper");
    gtk_widget_set_overflow(w->preview, GTK_OVERFLOW_HIDDEN);
    gtk_widget_set_cursor_from_name(w->preview, "text");
    gtk_widget_set_size_request(w->preview, 400, 200);
    name_control(w->preview, "Rendered text");
    gtk_accessible_update_property(GTK_ACCESSIBLE(w->preview), GTK_ACCESSIBLE_PROPERTY_DESCRIPTION,
        "Click to inspect a letter, drag to select, use the arrow keys, or type to change the text.", -1);
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(w->preview), draw_preview, w, NULL);
    g_signal_connect(w->preview, "resize", G_CALLBACK(on_resize), w);
    GtkGesture *drag = gtk_gesture_drag_new();
    g_signal_connect(drag, "drag-begin", G_CALLBACK(on_drag_begin), w);
    g_signal_connect(drag, "drag-update", G_CALLBACK(on_drag), w);
    gtk_widget_add_controller(w->preview, GTK_EVENT_CONTROLLER(drag));
    GtkEventController *scroll = gtk_event_controller_scroll_new(GTK_EVENT_CONTROLLER_SCROLL_BOTH_AXES), *keys = gtk_event_controller_key_new();
    g_signal_connect(scroll, "scroll", G_CALLBACK(on_scroll), w);
    g_signal_connect(keys, "key-pressed", G_CALLBACK(on_preview_key), w);
    gtk_widget_add_controller(w->preview, scroll);
    gtk_widget_add_controller(w->preview, keys);
    w->hint = caption("");
    gtk_label_set_ellipsize(GTK_LABEL(w->hint), PANGO_ELLIPSIZE_END);
    GtkWidget *header = ROW(heading("Preview"), space(), w->summary);
    gtk_widget_set_margin_top(header, 12);
    GtkWidget *workspace = COLUMN(10, source, field, header, w->preview, w->hint);
    gtk_widget_set_hexpand(workspace, TRUE);
    gtk_widget_add_css_class(workspace, "ot-workspace");
    return workspace;
}
static GtkWidget *make_sidebar(OTWindow *w) {
    static const char *const letters[] = {"<b>B</b>", "<i>I</i>", "<u>U</u>", "<s>S</s>"};
    static const char *const styles[] = {"Bold", "Italic", "Underline", "Strikethrough"};
    static const char *const sides[] = {"Center one line, and start longer text at the edge", "Left", "Center", "Right"};
    w->preferred = popup(w, "Preferred font", "Try this font first. Other loaded fonts fill in missing characters.", on_preferred, NULL);
    w->size_value = value_label("");
    w->size = slider(w, "Font size in pixels", NULL, 20, 160, 72, 1, 0, on_size);
    w->writing_mode = popup(w, "Writing mode", NULL, on_choice, ITEMS("Horizontal", "Vertical, right to left", "Vertical, left to right"));
    w->justify = popup(w, "Justification", "Arabic only lengthens horizontal Arabic lines within limits. Full stretches every wrapped line to the edge.",
        on_choice, ITEMS("None", "Arabic only", "Full"));
    GtkWidget *style = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0), *align = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_widget_add_css_class(style, "linked");
    gtk_widget_add_css_class(align, "linked");
    for (int i = 0; i < 4; ++i) {
        GtkWidget *letter = gtk_label_new(NULL), *made = w->styles[i] = gtk_toggle_button_new();
        gtk_label_set_markup(GTK_LABEL(letter), letters[i]);
        gtk_button_set_child(GTK_BUTTON(made), letter);
        char *help = g_strdup_printf("%s the selection, or all of the text", styles[i]);
        gtk_widget_set_tooltip_text(made, help);
        g_free(help);
        name_control(made, styles[i]);
        set_tag(made, i);
        gtk_widget_set_focus_on_click(made, FALSE);
        gtk_widget_add_css_class(made, "ot-small");
        g_signal_connect(made, "clicked", G_CALLBACK(on_style), w);
        gtk_box_append(GTK_BOX(style), made);
    }
    for (int i = 0; i < 4; ++i) {
        GtkWidget *made = w->alignments[i] = i ? gtk_toggle_button_new() : gtk_toggle_button_new_with_label("Auto");
        if (i) {
            GtkWidget *lines = gtk_drawing_area_new();
            set_tag(lines, i);
            gtk_widget_set_size_request(lines, 14, 14);
            gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(lines), draw_alignment, NULL, NULL);
            gtk_button_set_child(GTK_BUTTON(made), lines);
            gtk_toggle_button_set_group(GTK_TOGGLE_BUTTON(made), GTK_TOGGLE_BUTTON(w->alignments[0]));
        }
        gtk_widget_set_tooltip_text(made, sides[i]);
        name_control(made, i ? sides[i] : "Automatic");
        gtk_widget_set_focus_on_click(made, FALSE);
        gtk_widget_add_css_class(made, "ot-small");
        g_signal_connect(made, "toggled", G_CALLBACK(on_change), w);
        gtk_box_append(GTK_BOX(align), made);
    }
    turn(w->alignments[0], TRUE);
    w->overlays = check(w, "Show caret and selection", NULL, on_change);
    turn(w->overlays, TRUE);
    w->origins = check(w, "Show glyph origins and bytes", "Mark where each glyph is drawn, with its number in the font and the UTF-8 bytes it stands for.", on_change);
    w->fallback = value_label("");
    gtk_widget_add_css_class(w->fallback, "ot-caption");
    gtk_widget_set_tooltip_text(w->fallback, "The preferred font doesn't cover this text, so another loaded font is used.");
    w->font_name = label("—");
    gtk_label_set_ellipsize(GTK_LABEL(w->font_name), PANGO_ELLIPSIZE_END);
    gtk_widget_add_css_class(w->font_name, "ot-strong");
    w->script_name = value_label("—");
    w->direction = value_label("—");
    w->position = value_label("—");
    w->position_label = caption("UTF-8 offset");
    gtk_widget_set_tooltip_text(w->position, "Byte position in the original text. A selection shows the start and end offsets.");
    GtkWidget *details = COLUMN(7, w->font_name, ROW(caption("Script"), w->script_name), ROW(caption("Direction"), w->direction), ROW(w->position_label, w->position));

    static const struct { const char *title, *help; } panels[] = {
        {"Typography", "Edit font variations and OpenType features."}, {"Characters", "Underline styles, superscripts, emphasis marks, upright digits and images."},
        {"Paragraph", "Edit spacing, the line limit and the color palette."}, {"Shape", "Set the text along a curve, or turn it."},
        {"Effects", "Color the text and add an outline, shadow, glow or box."}};
    GtkWidget *grid = gtk_grid_new();
    gtk_grid_set_column_homogeneous(GTK_GRID(grid), TRUE);
    gtk_grid_set_row_spacing(GTK_GRID(grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(grid), 8);
    for (int i = 0; i < PANEL_COUNT; ++i) {
        GtkWidget *made = w->openers[i] = gtk_toggle_button_new_with_label(panels[i].title);
        gtk_widget_set_tooltip_text(made, panels[i].help);
        set_tag(made, i);
        g_signal_connect(made, "toggled", G_CALLBACK(on_opener), w);
        gtk_grid_attach(GTK_GRID(grid), made, i % 2, i / 2, 1, 1);
    }
    GMenu *formats = g_menu_new();
    static const char *const kinds[] = {"PNG Image…", "SVG Drawing…", "PDF Document…"};
    for (int i = 0; i < 3; ++i) append_item(formats, kinds[i], "ot.do", g_variant_new_int32(DO_EXPORT_PNG + i), 0, 0);
    GtkWidget *export = gtk_menu_button_new();
    gtk_menu_button_set_label(GTK_MENU_BUTTON(export), "Export");
    gtk_menu_button_set_menu_model(GTK_MENU_BUTTON(export), G_MENU_MODEL(formats));
    gtk_widget_set_tooltip_text(export, "Save the text as a PNG, SVG or PDF file.");
    g_object_unref(formats);
    gtk_grid_attach(GTK_GRID(grid), export, 1, 2, 1, 1);

    GtkWidget *sidebar = COLUMN(12, heading("Layout"), COLUMN(4, ROW(label("Preferred font"), space(), add_menu(w)), w->preferred), ROW(label("Style"), space(), style),
        COLUMN(2, ROW(label("Font size"), w->size_value), w->size), COLUMN(6, label("Writing mode"), w->writing_mode), ROW(label("Align"), space(), align),
        ROW(label("Justify"), w->justify), COLUMN(4, w->overlays, w->origins), separator(), ROW(heading("At the caret"), w->fallback), details, grid);
    gtk_widget_set_size_request(sidebar, 238, -1);
    gtk_widget_add_css_class(sidebar, "ot-sidebar");
    show_size(w);
    return sidebar;
}

static GtkWidget *make_type_panel(OTWindow *w) {
    static const char *const languages[] = {"bg", "he", "ja", "ko", "mk", "mr", "ota", "sr", "tr", "zh-Hans", "zh-Hant"};
    w->language = entry("Language of the text", "e.g. sr or zh-Hant", "Chooses regional letter forms and fonts for the language.");
    g_signal_connect(w->language, "activate", G_CALLBACK(on_language), w);
    GtkEventController *left = gtk_event_controller_focus_new();
    g_signal_connect(left, "leave", G_CALLBACK(on_language_left), w);
    gtk_widget_add_controller(w->language, left);
    GMenu *known = g_menu_new();
    for (guint i = 0; i < G_N_ELEMENTS(languages); ++i) append_item(known, languages[i], "ot.language", g_variant_new_string(languages[i]), 0, 0);
    GtkWidget *more = gtk_menu_button_new(), *tongue = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_menu_button_set_menu_model(GTK_MENU_BUTTON(more), G_MENU_MODEL(known));
    name_control(more, "Common languages");
    g_object_unref(known);
    gtk_widget_add_css_class(tongue, "linked");
    gtk_box_append(GTK_BOX(tongue), w->language);
    gtk_box_append(GTK_BOX(tongue), more);
    w->hinting = popup(w, "Fit to pixels", "Use the instructions in TrueType fonts. The preview then shows one pixel per point, as on a standard screen.",
        on_choice, ITEMS("Off", "Horizontal strokes", "Both directions"));
    w->faces = popup(w, "Font to edit", "Choose a font to edit. This keeps the original fallback order.", on_face, NULL);
    w->presets = popup(w, "Variation preset", NULL, on_preset, NULL);
    w->axes = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    w->variations = COLUMN(10, heading("Variations"), w->presets, w->axes);
    w->feature_menu = popup(w, "Available OpenType features", NULL, on_feature, NULL);
    w->feature = entry("Feature tag and value", "e.g. liga=1", NULL);
    g_signal_connect(w->feature, "activate", G_CALLBACK(on_apply_feature), w);
    w->apply = button(w, "Apply to all", NULL, G_CALLBACK(on_apply_feature));
    w->status = caption(feature_help);
    gtk_label_set_wrap(GTK_LABEL(w->status), TRUE);
    return COLUMN(12, ROW(side_label("Language"), tongue), ROW(side_label("Fit to pixels"), w->hinting), separator(), heading("Font to edit"), w->faces, w->variations,
        separator(), heading("OpenType features"), w->feature_menu, ROW(w->feature, w->apply), w->status);
}
static GtkWidget *make_paragraph_panel(OTWindow *w) {
    static const struct { const char *title; double low, high; const char *help; } controls[] = {
        {"Letters", -5, 20, "Arabic script stays joined and ignores letter spacing."}, {"Words", -10, 40, NULL}, {"Lines", -40, 60, NULL},
        {"Paragraphs", 0, 80, "Space between paragraphs."},
        {"First line", -120, 120, "Indent the first line of each paragraph. Below zero, indent the other lines instead, as in a list."},
        {"Tab stops", 0, 240, "Distance between tab stops. Auto is eight spaces."}};
    GtkWidget *rows[6];
    for (int i = 0; i < 6; ++i) {
        char *name = g_strdup_printf("%s spacing in pixels", controls[i].title);
        GtkWidget *made = w->spacing[i] = slider(w, name, controls[i].help, controls[i].low, controls[i].high, 0, 0.5, 60, on_spacing);
        g_free(name);
        set_tag(made, i);
        move_spacing(w, made);
        rows[i] = ROW(side_label(controls[i].title), made, readout_of(made));
    }
    w->tab_stops = entry("Listed tab stops", "Listed stops, e.g. 120, 240", "Increasing distances from the start of the line, in pixels. Regular stops follow the last one.");
    g_signal_connect(w->tab_stops, "changed", G_CALLBACK(on_stops), w);
    w->line_limit = popup(w, "Line limit", "End the last allowed line with an ellipsis when text remains.", on_choice, ITEMS("No limit", "1", "2", "3", "4", "5"));
    w->overflow = popup(w, "Text over the line limit", "How the last allowed line ends when text remains.", on_choice, ITEMS("Ellipsis", "Cut off"));
    w->line_breaks = popup(w, "Line breaks", "Even spacing weighs the whole paragraph. Equal lengths suits captions and titles.", on_choice,
        ITEMS("Fill each line", "Even spacing", "Equal lengths"));
    w->hyphens = popup(w, "Hyphenation", "Break words with a pattern file, such as those of the TeX hyphenation project.", on_hyphens, ITEMS("At soft hyphens only", "Choose Patterns…"));
    w->direction2 = popup(w, "Paragraph direction", "Order of mixed scripts, and the side where paragraphs begin.", on_choice, ITEMS("From the text", "Left to right", "Right to left"));
    w->punctuation = popup(w, "Chinese and Japanese punctuation", "Remove the blank half of Chinese and Japanese punctuation where marks meet.", on_choice,
        ITEMS("Full width", "Trim pairs", "Trim pairs and edges"));
    w->autospace = check(w, "Space Chinese and Japanese from other scripts", "Add an eighth of a character beside letters and digits.", on_change);
    w->ruby = check(w, "Read {text|reading} as ruby", "Set small readings beside the text. Use {text|a|b} for one reading per character.", on_change);
    w->palette = popup(w, "Color palette", "Choose a palette for fonts with color glyphs.", on_choice, NULL);
    w->palette_row = ROW(side_label("Palette"), w->palette);
    gtk_widget_set_visible(w->palette_row, FALSE);
    return COLUMN(10, heading("Spacing"), rows[0], rows[1], rows[2], rows[3], rows[4], rows[5], ROW(side_label(""), w->tab_stops), separator(),
        ROW(side_label("Line limit"), w->line_limit, w->overflow), ROW(side_label("Line breaks"), w->line_breaks), ROW(side_label("Hyphens"), w->hyphens),
        ROW(side_label("Direction"), w->direction2), ROW(side_label("Punctuation"), w->punctuation), w->autospace, w->ruby, w->palette_row,
        last_button(w, "Reset", G_CALLBACK(on_reset_paragraph)));
}
static void make_colors(OTWindow *w) {
    static const char *const names[] = {"Text color", "Second gradient color", "Outline color", "Shadow color", "Glow color", "Box color",
        "Middle gradient color", "Highlight color", "Underline color", "Emphasis color"};
    for (int i = 0; i < OT_COLOR_COUNT; ++i) {
        GtkColorDialog *dialog = gtk_color_dialog_new();
        gtk_color_dialog_set_title(dialog, names[i]);
        gtk_color_dialog_set_with_alpha(dialog, TRUE);
        w->colors[i] = gtk_color_dialog_button_new(dialog);
        gtk_widget_set_tooltip_text(w->colors[i], names[i]);
        name_control(w->colors[i], names[i]);
        gtk_widget_add_css_class(w->colors[i], "ot-color");
        g_signal_connect(w->colors[i], "notify::rgba", G_CALLBACK(i >= OT_UNDERLINE_COLOR ? on_ink : on_effects), w);
    }
}
static GtkWidget *make_effects_panel(OTWindow *w) {
    w->fill = popup(w, "Text fill", "Automatic follows the window in the preview and is black in exported files.", on_effects, ITEMS("Automatic", "One color", "Gradient", "Three colors"));
    w->box = popup(w, "Box", NULL, on_effects, ITEMS("None", "Whole text", "Each line"));
    w->highlight_mode = popup(w, "Highlight style", NULL, on_effects, ITEMS("Words so far", "Current word", "Words appear"));
    w->highlight = slider(w, "Highlighted share of the words in percent", "Color the text word by word, as in karaoke captions.", 0, 100, 0, 1, 58, on_highlight);
    return COLUMN(10, heading("Text"), ROW(side_label("Color"), w->fill, w->colors[OT_FILL_COLOR], w->colors[OT_MIDDLE_COLOR], w->colors[OT_SECOND_COLOR]),
        effect_row(w, "Angle", OT_ANGLE, 0, 360, "Direction of the gradient. 0° runs from left to right and 90° from top to bottom.", -1),
        effect_row(w, "Blur", OT_BLUR, 0, 32, "Soften the text itself.", -1), separator(),
        heading("Highlight"), ROW(side_label("Progress"), w->highlight, readout_of(w->highlight), w->colors[OT_HIGHLIGHT_COLOR]), ROW(side_label("Style"), w->highlight_mode), separator(),
        heading("Around the text"),
        effect_row(w, "Outline", OT_OUTLINE, 0, 16, "Width of the line around the text.", OT_OUTLINE_COLOR),
        effect_row(w, "Shadow", OT_SHADOW, 0, 24, "Distance to the right and down.", OT_SHADOW_COLOR),
        effect_row(w, "Softness", OT_SHADOW_BLUR, 0, 32, "Blur of the shadow.", -1),
        effect_row(w, "Glow", OT_GLOW, 0, 48, "How far the light reaches.", OT_GLOW_COLOR), separator(),
        heading("Behind the text"), ROW(side_label("Box"), w->box, w->colors[OT_BOX_COLOR]),
        effect_row(w, "Padding", OT_PADDING, 0, 48, "Space along each line. Half of it is added across the lines.", -1),
        effect_row(w, "Corners", OT_RADIUS, 0, 48, "Radius of the rounded corners.", -1),
        last_button(w, "Reset", G_CALLBACK(on_reset_effects)));
}
static GtkWidget *style_menu(OTWindow *w, const char *name, int bits, const char *const *titles, const char *help) {
    GtkWidget *menu = popup(w, name, help, on_character_choice, titles);
    set_tag(menu, bits);
    return menu;
}
static GtkWidget *style_box(OTWindow *w, const char *title, int bits, const char *help) {
    GtkWidget *box = check(w, title, help, on_character);
    set_tag(box, bits);
    return box;
}
static void on_insert_image(GtkButton *made, gpointer data) { (void)made; insert_image(data); }
static GtkWidget *make_characters_panel(OTWindow *w) {
    w->line_style = style_menu(w, "Underline style", OT_LINE_MASK | OT_UNDERLINE, ITEMS("Solid", "Double", "Dotted", "Dashed", "Wavy"), "Choosing a style also underlines the text.");
    w->line_colored = style_box(w, "Own color", OT_LINE_COLORED | OT_UNDERLINE, "Without its own color, an underline takes the color of the text.");
    w->raise = style_menu(w, "Position", OT_POSITION_MASK, ITEMS("Normal", "Superscript", "Subscript"), "Shrink and move the text by the amounts that the font recommends.");
    const int marks = OT_EMPHASIS_MASK | OT_OPEN | OT_EMPHASIS_COLORED;
    w->emphasis = style_menu(w, "Emphasis mark", marks, ITEMS("None", "Dot", "Circle", "Double circle", "Triangle", "Sesame"), "Small marks beside each character, as in Chinese and Japanese.");
    w->emphasis_open = style_box(w, "Open", marks, "Use the outlined form of the mark.");
    w->emphasis_colored = style_box(w, "Own color", marks, "Without its own color, a mark takes the color of the text.");
    w->digits = style_menu(w, "Upright digits", OT_DIGITS_MASK, ITEMS("Off", "Up to 2", "Up to 3", "Up to 4"), "In vertical text, set short numbers upright in the space of one character.");
    w->combine = style_box(w, "Fit the selection into one character", OT_COMBINE, "In vertical text, set the selected text upright in the space of one character.");
    GtkWidget *panel = COLUMN(10, caption("Changes apply to the selection, or to all of the text."),
        heading("Underline"), ROW(side_label("Style"), w->line_style), ROW(side_label(""), w->line_colored, space(), w->colors[OT_UNDERLINE_COLOR]), separator(),
        ROW(side_label("Position"), w->raise), separator(),
        heading("Emphasis marks"), ROW(side_label("Mark"), w->emphasis, w->emphasis_open), ROW(side_label(""), w->emphasis_colored, space(), w->colors[OT_EMPHASIS_COLOR]), separator(),
        heading("In vertical text"), ROW(side_label("Digits"), w->digits), w->combine, last_button(w, "Clear Styles", G_CALLBACK(on_clear_styles)), separator(),
        heading("Images"), ROW(button(w, "Insert Image…", "Put a PNG image in the text at the caret.", G_CALLBACK(on_insert_image)), space()),
        effect_row(w, "Height", OT_IMAGE_HEIGHT, 0, 400, "Height of every image in the text.", -1),
        effect_row(w, "Lower by", OT_IMAGE_DROP, -100, 100, "How far images reach below the line of the text.", -1));
    show_effect(w->effects[OT_IMAGE_HEIGHT]);
    show_effect(w->effects[OT_IMAGE_DROP]);
    return panel;
}
static GtkWidget *make_shape_panel(OTWindow *w) {
    w->shape = popup(w, "Shape of the line", "Horizontal text can follow a curve. More lines run beside the first.", on_effects, ITEMS("Straight", "Arc", "Circle", "Wave", "Custom path"));
    w->path_field = entry("Custom path", NULL, "One outline in SVG path syntax, in pixels.");
    gtk_editable_set_text(GTK_EDITABLE(w->path_field), "M 0 200 Q 200 0 400 200");
    g_signal_connect(w->path_field, "changed", G_CALLBACK(on_change), w);
    w->path_note = caption("Enter one outline in SVG path syntax.");
    gtk_widget_add_css_class(w->path_note, "ot-error");
    return COLUMN(10, ROW(side_label("Line"), w->shape), effect_row(w, "Size", OT_PATH_SIZE, 100, 1000, "Width of the curve.", -1), ROW(side_label("Path"), w->path_field), w->path_note,
        separator(), effect_row(w, "Rotation", OT_ROTATE, -180, 180, "Turn the text clockwise.", -1), last_button(w, "Reset", G_CALLBACK(on_reset_shape)));
}
static GtkWidget *scrolled(GtkWidget *content) {
    GtkWidget *scroller = gtk_scrolled_window_new();
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroller), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroller), content);
    gtk_widget_set_vexpand(scroller, TRUE);
    return scroller;
}
static GtkWidget *make_side(OTWindow *w) {
    w->panels = gtk_stack_new();
    gtk_stack_set_hhomogeneous(GTK_STACK(w->panels), TRUE);
    make_colors(w);
    GtkWidget *panels[] = {make_type_panel(w), make_characters_panel(w), make_paragraph_panel(w), make_shape_panel(w), make_effects_panel(w)};
    static const char *const names[] = {"Typography", "Characters", "Paragraph", "Shape", "Effects"};
    for (int i = 0; i < PANEL_COUNT; ++i) {
        gtk_widget_add_css_class(panels[i], "ot-panel");
        gtk_stack_add_named(GTK_STACK(w->panels), scrolled(panels[i]), names[i]);
    }
    w->panel_title = heading("");
    GtkWidget *shut = gtk_button_new_with_label("✕");
    gtk_button_set_has_frame(GTK_BUTTON(shut), FALSE);
    gtk_widget_set_tooltip_text(shut, "Close the panel");
    name_control(shut, "Close the panel");
    g_signal_connect(shut, "clicked", G_CALLBACK(on_close_panel), w);
    GtkWidget *top = ROW(w->panel_title, space(), shut);
    gtk_widget_add_css_class(top, "ot-panel-title");
    GtkWidget *inner = COLUMN(0, top, w->panels);
    gtk_widget_set_size_request(inner, PANEL_WIDTH - 1, -1);
    w->side = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_box_append(GTK_BOX(w->side), gtk_separator_new(GTK_ORIENTATION_VERTICAL));
    gtk_box_append(GTK_BOX(w->side), inner);
    gtk_widget_set_visible(w->side, FALSE);
    reset_effects(w);
    reset_shape(w);
    return w->side;
}
static void on_language_choice(GSimpleAction *action, GVariant *name, gpointer data) {
    (void)action;
    gtk_editable_set_text(GTK_EDITABLE(((OTWindow *)data)->language), g_variant_get_string(name, NULL));
    edit_language(data);
}
static void make_menus(OTWindow *w) {
    GSimpleActionGroup *actions = g_simple_action_group_new();
    GSimpleAction *run = g_simple_action_new("do", G_VARIANT_TYPE_INT32), *language = g_simple_action_new("language", G_VARIANT_TYPE_STRING);
    g_signal_connect(run, "activate", G_CALLBACK(on_action), w);
    g_signal_connect(language, "activate", G_CALLBACK(on_language_choice), w);
    g_action_map_add_action(G_ACTION_MAP(actions), G_ACTION(run));
    g_action_map_add_action(G_ACTION_MAP(actions), G_ACTION(language));
    gtk_widget_insert_action_group(w->window, "ot", G_ACTION_GROUP(actions));
    g_object_unref(run);
    g_object_unref(language);
    g_object_unref(actions);
    static const char *const titles[] = {"File", "Edit", "Format"};
    GMenu *bar = g_menu_new(), *menu = NULL, *section = NULL;
    for (int i = 0; i < DO_COUNT; ++i) {
        if (!i || commands[i].menu / 10 != commands[i - 1].menu / 10) {
            menu = g_menu_new();
            g_menu_append_submenu(bar, titles[commands[i].menu / 10], G_MENU_MODEL(menu));
            g_object_unref(menu);
        }
        if (!i || commands[i].menu != commands[i - 1].menu) {
            section = g_menu_new();
            g_menu_append_section(menu, NULL, G_MENU_MODEL(section));
            g_object_unref(section);
        }
        append_item(section, commands[i].title, "ot.do", g_variant_new_int32(i), commands[i].key, commands[i].held);
    }
    w->bar = gtk_popover_menu_bar_new_from_model(G_MENU_MODEL(bar));
    g_object_unref(bar);
}
OTWindow *ot_open(void) {
    if (!start_gtk("ottoinspect", "OttoText 2")) return NULL;
    add_style(".ot-heading { font-weight: bold; font-size: 1.1em; } .ot-strong { font-weight: 600; } .ot-caption, .ot-value { font-size: 0.92em; } .ot-caption { opacity: 0.72; }"
        " .ot-value { font-feature-settings: \"tnum\"; } .ot-warning { color: @warning_color; opacity: 1; } .ot-error { color: @error_color; opacity: 1; }"
        " .ot-input { font-size: 17px; padding: 6px 8px; } .ot-hollow { font-size: 17px; padding: 7px 9px; opacity: 0.5; }"
        " .ot-paper { border-radius: 9px; box-shadow: inset 0 0 0 1px alpha(currentColor, 0.18); }"
        " .ot-paper:focus-visible { outline: 2px solid alpha(currentColor, 0.35); outline-offset: 1px; }"
        " .ot-workspace { padding: 16px 20px 14px 20px; } .ot-sidebar { padding: 16px 18px; } .ot-panel { padding: 4px 18px 18px 18px; } .ot-panel-title { padding: 12px 10px 8px 18px; }"
        " .ot-sidebar button, .ot-panel button, .ot-panel entry { min-height: 24px; padding-top: 2px; padding-bottom: 2px; }"
        " .ot-sidebar scale, .ot-panel scale { padding: 6px 4px; } button.ot-small { min-width: 20px; padding: 2px 9px; } .ot-color > button { padding: 2px; min-height: 20px; }");
    OTWindow *w = g_new0(OTWindow, 1);
    w->panel = w->caret_face = -1;
    w->sliders = g_ptr_array_new();
    w->sample_texts = g_ptr_array_new_with_free_func(g_free);
    w->edits = g_ptr_array_new_with_free_func(edit_free);
    w->files = g_ptr_array_new_with_free_func(file_free);
    w->marks = g_ptr_array_new_with_free_func(mark_free);
    w->features = g_array_new(FALSE, FALSE, sizeof(OTFeature));
    w->stops = g_array_new(FALSE, FALSE, sizeof(double));
    w->selection = g_array_new(FALSE, FALSE, sizeof(graphene_rect_t));
    g_queue_init(&w->input_events);
    w->window = gtk_window_new();
    gtk_window_set_title(GTK_WINDOW(w->window), "OttoText 2");
    gtk_window_set_default_size(GTK_WINDOW(w->window), 1060, 810);
    make_menus(w);
    GtkWidget *content = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_box_append(GTK_BOX(content), make_workspace(w));
    /* The panels come first, as the settings beside them change some of the same controls. */
    GtkWidget *side = make_side(w);
    gtk_box_append(GTK_BOX(content), gtk_separator_new(GTK_ORIENTATION_VERTICAL));
    GtkWidget *settings = scrolled(make_sidebar(w));
    gtk_box_append(GTK_BOX(content), settings);
    gtk_box_append(GTK_BOX(content), side);
    gtk_widget_set_hexpand(settings, FALSE);
    gtk_widget_set_hexpand(side, FALSE);
    gtk_window_set_child(GTK_WINDOW(w->window), COLUMN(0, w->bar, content));
    when_menus_close(w->bar, G_CALLBACK(on_menu_closed), w);
    GtkEventController *keys = gtk_event_controller_key_new();
    gtk_event_controller_set_propagation_phase(keys, GTK_PHASE_CAPTURE);
    g_signal_connect(keys, "key-pressed", G_CALLBACK(on_window_key), w);
    gtk_widget_add_controller(w->window, keys);
    GtkDropTarget *drop = gtk_drop_target_new(GDK_TYPE_FILE_LIST, GDK_ACTION_COPY);
    g_signal_connect(drop, "drop", G_CALLBACK(on_drop), w);
    gtk_widget_add_controller(w->window, GTK_EVENT_CONTROLLER(drop));
    g_signal_connect(w->window, "notify::focus-widget", G_CALLBACK(on_focus), w);
    g_signal_connect(w->window, "close-request", G_CALLBACK(on_close), w);
    gtk_window_present(GTK_WINDOW(w->window));
    g_signal_connect(gtk_native_get_surface(GTK_NATIVE(w->window)), "notify::scale", G_CALLBACK(on_scale), w);
    gtk_widget_grab_focus(w->input);
    gint64 until = g_get_monotonic_time() + 3 * G_USEC_PER_SEC;
    while (gtk_widget_get_width(w->preview) <= 0 && g_get_monotonic_time() < until) if (!g_main_context_iteration(NULL, FALSE)) g_usleep(1000);
    return w;
}
void ot_close(OTWindow *w) {
    if (!w) return;
    if (w->leaving) g_source_remove(w->leaving);
    g_clear_weak_pointer(&w->focus);
    g_signal_handlers_disconnect_by_data(w->window, w);
    g_signal_handlers_disconnect_by_data(gtk_native_get_surface(GTK_NATIVE(w->window)), w);
    ++quiet;
    gtk_window_destroy(GTK_WINDOW(w->window));
    while (g_main_context_iteration(NULL, FALSE)) {}
    --quiet;
    /* A pending dialog callback can still access the window state after GTK destroys the window. */
    if (w->asking) return;
    g_ptr_array_free(w->sliders, TRUE);
    g_ptr_array_free(w->sample_texts, TRUE);
    g_ptr_array_free(w->edits, TRUE);
    g_ptr_array_free(w->files, TRUE);
    g_ptr_array_free(w->marks, TRUE);
    g_array_free(w->features, TRUE);
    g_array_free(w->stops, TRUE);
    g_array_free(w->selection, TRUE);
    g_queue_clear_full(&w->input_events, g_free);
    g_object_unref(w->families);
    if (w->bitmap) cairo_surface_destroy(w->bitmap);
    g_free(w->shown_language);
    g_free(w->folder);
    g_free(w->exported);
    g_free(w->taken_name);
    g_free(w);
}
static gboolean on_time(gpointer late) { *(gboolean *)late = TRUE; return G_SOURCE_REMOVE; }
int32_t ot_poll(OTWindow *w) {
    if (!w->events && g_queue_is_empty(&w->input_events)) {
        gboolean late = FALSE;
        guint timer = g_timeout_add(30, on_time, &late);
        while (!late && !w->events && g_queue_is_empty(&w->input_events)) g_main_context_iteration(NULL, TRUE);
        if (!late) g_source_remove(timer);
    }
    /* Bound event processing so a continuous stream of slider changes cannot starve redraws. */
    gint64 until = g_get_monotonic_time() + 8000;
    while (g_queue_is_empty(&w->input_events) && g_get_monotonic_time() < until && g_main_context_iteration(NULL, FALSE)) {}
    int32_t events = w->events;
    w->events = 0;
    OTInput *input = g_queue_pop_head(&w->input_events);
    if (input) { events |= input->flags; w->pointer_x = input->x; w->pointer_y = input->y; g_free(input); }
    return events;
}

void ot_add_sample(OTWindow *w, const uint8_t *name, int32_t name_length, const uint8_t *text, int32_t text_length) {
    char *title = string(name, name_length);
    g_ptr_array_add(w->sample_texts, string(text, text_length));
    add_choice(w->samples, title);
    g_free(title);
}
static void set_label(GtkWidget *control, const char *text) { gtk_label_set_text(GTK_LABEL(control), text); }
void ot_summary(OTWindow *w, int32_t lines, int32_t glyphs, int32_t missing, int32_t clipped, int32_t metal) {
    const char *unit = ot_writing_mode(w) ? "column" : "line";
    char *text = g_strdup_printf("%d %s%s   ·   %d glyph%s   ·   %s", lines, unit, lines == 1 ? "" : "s", glyphs, glyphs == 1 ? "" : "s", metal ? "Metal" : "CPU");
    set_label(w->summary, text);
    g_free(text);
    if (missing) {
        text = g_strdup_printf("%d missing glyph%s. Try a different sample or load another font.", missing, missing == 1 ? "" : "s");
        show_hint(w, text, "ot-warning");
        g_free(text);
    } else show_hint(w, clipped == 2 ? "Scroll the preview to see the rest of the text." : clipped ? "Some text is outside the preview. Reduce the font size or enlarge the window." :
        !gtk_text_buffer_get_char_count(w->text) ? "Type above or choose a sample to get started." : "Click a letter to inspect its font, or drag to select. Type to change the text.", NULL);
}
static void tag_text(uint32_t tag, char text[5]) { for (int i = 0; i < 4; ++i) { char c = (char)(tag >> (24 - 8 * i)); text[i] = c >= 32 && c < 127 ? c : '?'; } text[4] = 0; }
static const char *known_name(const char *tag, const char *const (*names)[2], guint count) {
    for (guint i = 0; i < count; ++i) if (!strcmp(tag, names[i][0])) return names[i][1];
    return NULL;
}
static char *script_title(uint32_t script) {
    static const char *const names[][2] = {{"latn", "Latin"}, {"arab", "Arabic"}, {"cyrl", "Cyrillic"}, {"hani", "Han"}, {"kana", "Kana"}, {"hang", "Hangul"}, {"dev2", "Devanagari"},
        {"hebr", "Hebrew"}, {"thai", "Thai"}, {"bng2", "Bengali"}, {"tml2", "Tamil"}, {"gjr2", "Gujarati"}, {"gur2", "Gurmukhi"}, {"tel2", "Telugu"}, {"knd2", "Kannada"}, {"mlm2", "Malayalam"}};
    char tag[5];
    tag_text(script, tag);
    const char *name = known_name(tag, names, G_N_ELEMENTS(names));
    return g_strdup(name ? name : tag);
}
void ot_context(OTWindow *w, int32_t face, uint32_t script, int32_t rtl, int32_t anchor, int32_t caret) {
    w->caret_face = face;
    gboolean has_font = face >= 0 && face < item_count(w->faces), range = anchor != caret;
    set_label(w->fallback, has_font && face != ot_preferred_face(w) ? "Fallback font" : "");
    const char *name = has_font ? gtk_string_list_get_string(items_of(w->faces), (guint)face) : "No font at caret";
    set_label(w->font_name, name);
    gtk_widget_set_tooltip_text(w->font_name, name);
    char *title = has_font ? script_title(script) : g_strdup("—");
    set_label(w->script_name, title);
    g_free(title);
    set_label(w->direction, !has_font ? "—" : ot_writing_mode(w) ? "Top to bottom" : rtl ? "Right to left" : "Left to right");
    set_label(w->position_label, range ? "UTF-8 selection" : "UTF-8 offset");
    char *place = range ? g_strdup_printf("%d–%d", MIN(anchor, caret), MAX(anchor, caret)) : g_strdup_printf("%d", caret);
    set_label(w->position, place);
    g_free(place);
    gtk_widget_set_sensitive(w->combine, ot_writing_mode(w) && (range || is_on(w->combine)));
    gtk_widget_set_sensitive(w->digits, ot_writing_mode(w) != 0);
    gtk_button_set_label(GTK_BUTTON(w->apply), range ? "Apply to selection" : "Apply to all");
}
void ot_preview_error(OTWindow *w, const uint8_t *message, int32_t length) {
    g_clear_pointer(&w->bitmap, cairo_surface_destroy);
    g_array_set_size(w->selection, 0);
    g_ptr_array_set_size(w->marks, 0);
    w->caret = GRAPHENE_RECT_INIT(0, 0, 0, 0);
    gtk_widget_queue_draw(w->preview);
    set_label(w->summary, "Preview unavailable");
    char *text = string(message, length);
    show_hint(w, text, "ot-error");
    g_free(text);
    ot_context(w, -1, 0, 0, 0, 0);
}
void ot_set_justify(OTWindow *w, int32_t choice) { choose(w->justify, choice); }
int32_t ot_justify(OTWindow *w) { return chosen(w->justify); }
double ot_spacing(OTWindow *w, int32_t which) { return value_of(w->spacing[which]); }
int32_t ot_max_lines(OTWindow *w) { return chosen(w->line_limit); }
int32_t ot_alignment(OTWindow *w) { for (int i = 1; i < 4; ++i) if (is_on(w->alignments[i])) return i; return 0; }
int32_t ot_direction(OTWindow *w) { return chosen(w->direction2); }
int32_t ot_style(OTWindow *w, int32_t *on) {
    int32_t pressed = w->pressed, bits = 0;
    w->pressed = 0;
    for (int i = 0; i < 4; ++i) if (is_on(w->styles[i])) bits |= 1 << i;
    bits |= chosen(w->line_style) << OT_LINE_SHIFT | chosen(w->raise) << OT_POSITION_SHIFT | chosen(w->emphasis) << OT_EMPHASIS_SHIFT;
    if (chosen(w->digits) > 0) bits |= (chosen(w->digits) + 1) << OT_DIGITS_SHIFT;
    if (is_on(w->emphasis_open)) bits |= OT_OPEN;
    if (is_on(w->combine)) bits |= OT_COMBINE;
    if (is_on(w->line_colored)) bits |= OT_LINE_COLORED;
    if (is_on(w->emphasis_colored)) bits |= OT_EMPHASIS_COLORED;
    *on = bits;
    return pressed;
}
void ot_set_style(OTWindow *w, int32_t on, uint32_t line, uint32_t emphasis) {
    #define SETTLED(bits) (!(w->pressed & (bits)))
    if (SETTLED(OT_LINE_MASK)) choose(w->line_style, (on & OT_LINE_MASK) >> OT_LINE_SHIFT);
    if (SETTLED(OT_POSITION_MASK)) choose(w->raise, (on & OT_POSITION_MASK) >> OT_POSITION_SHIFT);
    if (SETTLED(OT_DIGITS_MASK)) choose(w->digits, MAX(0, ((on & OT_DIGITS_MASK) >> OT_DIGITS_SHIFT) - 1));
    if (SETTLED(OT_COMBINE)) turn(w->combine, (on & OT_COMBINE) != 0);
    if (SETTLED(OT_LINE_COLORED)) {
        turn(w->line_colored, (on & OT_LINE_COLORED) != 0);
        if (on & OT_LINE_COLORED && color_of(w->colors[OT_UNDERLINE_COLOR]) != line) set_color(w->colors[OT_UNDERLINE_COLOR], line);
    }
    if (SETTLED(OT_EMPHASIS_MASK)) {
        choose(w->emphasis, (on & OT_EMPHASIS_MASK) >> OT_EMPHASIS_SHIFT);
        turn(w->emphasis_open, (on & OT_OPEN) != 0);
        turn(w->emphasis_colored, (on & OT_EMPHASIS_COLORED) != 0);
        if (on & OT_EMPHASIS_COLORED && color_of(w->colors[OT_EMPHASIS_COLOR]) != emphasis) set_color(w->colors[OT_EMPHASIS_COLOR], emphasis);
    }
    for (int i = 0; i < 4; ++i) if (SETTLED(1 << i)) turn(w->styles[i], (on >> i & 1) != 0);
    #undef SETTLED
}
int32_t ot_hinting(OTWindow *w) { return chosen(w->hinting); }
void ot_set_hinting(OTWindow *w, int32_t mode) { choose(w->hinting, mode); }
int32_t ot_language(OTWindow *w, uint8_t *bytes, int32_t capacity) {
    if (!w->language_edited) return -1;
    char *text = g_strstrip(g_strdup(gtk_editable_get_text(GTK_EDITABLE(w->language))));
    int32_t length = give(text, bytes, capacity);
    g_free(text);
    return length;
}
void ot_set_language(OTWindow *w, const uint8_t *bytes, int32_t length) {
    g_free(w->shown_language);
    w->shown_language = string(bytes, length);
    gtk_editable_set_text(GTK_EDITABLE(w->language), w->shown_language);
}
int32_t ot_take_file(OTWindow *w, int32_t *kind, uint8_t *bytes, int32_t capacity) {
    if (!w->files->len) return -1;
    OTFile *file = g_ptr_array_index(w->files, 0);
    *kind = w->taken_kind = file->kind;
    g_free(w->taken_name);
    w->taken_name = file->kind == 1 ? g_strdup(file->path) : g_path_get_basename(file->path);
    int32_t length = give(file->path, bytes, capacity);
    g_ptr_array_remove_index(w->files, 0);
    return length;
}
void ot_file_result(OTWindow *w, int32_t face, int32_t failed) {
    if (failed) {
        GtkAlertDialog *alert = gtk_alert_dialog_new("“%s” could not be added", w->taken_name ? w->taken_name : "");
        gtk_alert_dialog_set_detail(alert, w->taken_kind == 2 ? "Use a pattern file of the TeX hyphenation project, or a list of patterns with spaces between them." :
            w->taken_kind == 3 ? "Images in text must be PNG files. This one may be damaged or too large." :
            "OttoText reads TrueType, OpenType, WOFF and WOFF2 fonts. This one may be damaged, or keep its letters in a private format.");
        gtk_alert_dialog_show(alert, GTK_WINDOW(w->window));
        g_object_unref(alert);
        return;
    }
    if (w->taken_kind == 2) {
        ++quiet;
        gtk_string_list_splice(items_of(w->hyphens), 1, w->has_patterns ? 1 : 0, (const char *const[]){w->taken_name, NULL});
        --quiet;
        w->has_patterns = TRUE;
        choose(w->hyphens, 1);
    }
    w->events |= OT_CHANGED;
    if (w->taken_kind >= 2) return;
    choose(w->preferred, face);
    choose(w->faces, face);
    w->events |= OT_FACE;
}
void ot_insert_object(OTWindow *w) {
    gtk_text_buffer_begin_user_action(w->text);
    gtk_text_buffer_delete_selection(w->text, TRUE, TRUE);
    gtk_text_buffer_insert_at_cursor(w->text, "\xef\xbf\xbc", -1);
    gtk_text_buffer_end_user_action(w->text);
}
int32_t ot_hyphenate(OTWindow *w) { return w->has_patterns && chosen(w->hyphens) == 1; }
int32_t ot_clip(OTWindow *w) { return chosen(w->overflow) == 1; }
double ot_tab_stop(OTWindow *w, int32_t which) { return which >= 0 && (guint)which < w->stops->len ? g_array_index(w->stops, double, which) : -1; }
int32_t ot_highlight_mode(OTWindow *w) { return chosen(w->highlight_mode); }
int32_t ot_path(OTWindow *w, uint8_t *bytes, int32_t capacity) {
    double d = value_of(w->effects[OT_PATH_SIZE]), r = d / 2;
    char *path = NULL;
    switch (chosen(w->shape)) {
        case 1: path = g_strdup_printf("M 0 0 A %g %g 0 0 1 %g 0", d * 0.6, d * 0.6, d); break;
        /* Start the circular path at the bottom so centered text lands at the top. */
        case 2: path = g_strdup_printf("M %g %g A %g %g 0 0 1 %g 0 A %g %g 0 0 1 %g %g", r, d, r, r, r, r, r, r, d); break;
        case 3: path = g_strdup_printf("M 0 0 C %g %g %g %g %g 0 S %g %g %g 0", d / 6, -d / 5, d / 3, -d / 5, r, d * 5 / 6, d / 5, d); break;
        case 4: path = g_strdup(gtk_editable_get_text(GTK_EDITABLE(w->path_field))); break;
        default: return -1;
    }
    int32_t length = give(path, bytes, capacity);
    g_free(path);
    return length;
}
void ot_path_result(OTWindow *w, int32_t failed) { gtk_widget_set_visible(w->path_note, failed != 0); }
int32_t ot_gpu_shaping(OTWindow *w) { return w->gpu_shaping; }
void ot_set_gpu_shaping(OTWindow *w, int32_t on) { w->gpu_shaping = on != 0; }
double ot_scale(OTWindow *w) { return CLAMP(gdk_surface_get_scale(gtk_native_get_surface(GTK_NATIVE(w->window))), 1, 2); }
double ot_scroll(OTWindow *w, double limit) { return w->scroll = round(MIN(MAX(0, limit), MAX(0, w->scroll))); }
void ot_scroll_to(OTWindow *w, double at) {
    if (at == w->scroll) return;
    w->scroll = at;
    w->events |= OT_CHANGED;
}
void ot_selection(OTWindow *w, int32_t *start, int32_t *end) {
    GtkTextIter low, high;
    gtk_text_buffer_get_selection_bounds(w->text, &low, &high);
    *start = bytes_before(w, &low);
    *end = bytes_before(w, &high);
}
void ot_set_selection(OTWindow *w, int32_t start, int32_t end) {
    char *text = whole_text(w);
    int32_t length = (int32_t)strlen(text);
    if (start >= 0 && end >= start && end <= length && (text[start] & 0xc0) != 0x80 && (text[end] & 0xc0) != 0x80) {
        GtkTextIter low, high;
        gtk_text_buffer_get_iter_at_offset(w->text, &low, (int)g_utf8_strlen(text, start));
        gtk_text_buffer_get_iter_at_offset(w->text, &high, (int)g_utf8_strlen(text, end));
        ++quiet;
        gtk_text_buffer_select_range(w->text, &high, &low);
        gtk_text_view_scroll_mark_onscreen(GTK_TEXT_VIEW(w->input), gtk_text_buffer_get_insert(w->text));
        --quiet;
    }
    g_free(text);
}
double ot_highlight(OTWindow *w) { return value_of(w->highlight) / 100; }
int32_t ot_line_breaks(OTWindow *w) { return chosen(w->line_breaks); }
int32_t ot_punctuation(OTWindow *w) { return chosen(w->punctuation); }
int32_t ot_autospace(OTWindow *w) { return is_on(w->autospace); }
int32_t ot_ruby(OTWindow *w) { return is_on(w->ruby); }
int32_t ot_fill(OTWindow *w) { return chosen(w->fill); }
int32_t ot_box(OTWindow *w) { return chosen(w->box); }
double ot_effect(OTWindow *w, int32_t which) { return value_of(w->effects[which]); }
uint32_t ot_effect_color(OTWindow *w, int32_t which) { return color_of(w->colors[which]); }
int32_t ot_export(OTWindow *w, int32_t *format, uint8_t *path, int32_t capacity) {
    if (!w->exported || strlen(w->exported) > (size_t)MAX(0, capacity)) return -1;
    const char *dot = strrchr(w->exported, '.');
    *format = !dot ? 0 : !g_ascii_strcasecmp(dot, ".svg") ? 1 : !g_ascii_strcasecmp(dot, ".pdf") ? 2 : 0;
    return give(w->exported, path, capacity);
}
void ot_export_result(OTWindow *w, const uint8_t *message, int32_t length) {
    char *base = g_path_get_basename(w->exported ? w->exported : ""), *text = length ? string(message, length) : g_strdup_printf("Saved %s.", base);
    show_hint(w, text, length ? "ot-error" : NULL);
    if (!length) gtk_widget_set_tooltip_text(w->hint, w->exported);
    g_free(text);
    g_free(base);
}
void ot_palettes(OTWindow *w, int32_t count) {
    clear_choices(w->palette);
    for (int32_t i = 0; i < count; ++i) { char *name = g_strdup_printf("%d", i); add_choice(w->palette, name); g_free(name); }
    if (count > 0) choose(w->palette, 0);
    gtk_widget_set_visible(w->palette_row, count > 1);
}
int32_t ot_palette(OTWindow *w) { return MAX(0, chosen(w->palette)); }
uint32_t ot_text_color(OTWindow *w) {
    GdkRGBA ink;
    gtk_widget_get_color(w->preview, &ink);
    return packed(&ink);
}
int32_t ot_edit(OTWindow *w, int32_t *start, int32_t *end, uint8_t *bytes, int32_t capacity) {
    if (!w->edits->len) return -1;
    OTEdit *edit = g_ptr_array_index(w->edits, 0);
    size_t length = strlen(edit->text);
    int32_t result = -2;
    if (capacity >= 0 && length <= (size_t)capacity) {
        *start = edit->start;
        *end = edit->end;
        memcpy(bytes, edit->text, length);
        result = (int32_t)length;
    }
    g_ptr_array_remove_index(w->edits, 0);
    return result;
}
void ot_set_writing_mode(OTWindow *w, int32_t mode) { choose(w->writing_mode, mode); w->events |= OT_CHANGED; }
int32_t ot_writing_mode(OTWindow *w) { return chosen(w->writing_mode); }
/* Names in fonts are UTF-16 with the high byte first. */
static char *font_name(const uint8_t *bytes, int32_t count, const char *otherwise) {
    char *name = count > 0 ? g_convert((const char *)bytes, count, "UTF-8", "UTF-16BE", NULL, NULL, NULL) : NULL;
    return name && *name ? name : (g_free(name), g_strdup(otherwise));
}
void ot_type_face(OTWindow *w, const uint8_t *bytes, int32_t count) {
    char *title = font_name(bytes, count, "Font");
    GtkWidget *menus[] = {w->faces, w->preferred};
    for (int i = 0; i < 2; ++i) {
        add_choice(menus[i], title);
        if (item_count(menus[i]) == 1) choose(menus[i], 0);
    }
    gtk_widget_set_sensitive(w->preferred, item_count(w->preferred) > 1);
    g_free(title);
}
int32_t ot_preferred_face(OTWindow *w) { return chosen(w->preferred); }
void ot_type_reset(OTWindow *w) {
    clear_choices(w->presets);
    add_choice(w->presets, "Current axes");
    add_choice(w->presets, "Default instance");
    choose(w->presets, 0);
    for (GtkWidget *row; (row = gtk_widget_get_first_child(w->axes));) gtk_box_remove(GTK_BOX(w->axes), row);
    g_ptr_array_set_size(w->sliders, 0);
    gtk_widget_set_visible(w->variations, FALSE);
}
void ot_type_preset(OTWindow *w, const uint8_t *bytes, int32_t count) { char *name = font_name(bytes, count, "Instance"); add_choice(w->presets, name); g_free(name); }
void ot_type_select_preset(OTWindow *w, int32_t which) { choose(w->presets, which + 2); }
void ot_type_axis(OTWindow *w, uint32_t tag, double low, double high, double value) {
    static const char *const names[][2] = {{"wght", "Weight"}, {"wdth", "Width"}, {"slnt", "Slant"}, {"ital", "Italic"}, {"opsz", "Optical size"}};
    char raw[5];
    tag_text(tag, raw);
    const char *name = known_name(raw, names, G_N_ELEMENTS(names));
    ++quiet;
    GtkWidget *title = side_label(name ? name : raw), *made = slider(w, name ? name : raw, NULL, low, MAX(high, low + 1e-6), value, high - low > 10 ? 1 : 0.01, 60, on_axis);
    --quiet;
    gtk_widget_set_tooltip_text(title, raw);
    show_axis(made);
    g_ptr_array_add(w->sliders, made);
    gtk_box_append(GTK_BOX(w->axes), ROW(title, made, readout_of(made)));
    gtk_widget_set_visible(w->variations, TRUE);
}
void ot_type_feature_list(OTWindow *w, uint32_t script, uint32_t language, int32_t count) {
    char raw[5], tongue[5], *title = script_title(script);
    tag_text(script, raw);
    tag_text(language, tongue);
    char *text = g_strdup_printf("%s for %s (%s)%s%s", count < 0 ? "Could not read features" : count == 0 ? "No features" : "Choose a feature", title, raw,
        language ? " / " : "", language ? tongue : "");
    clear_choices(w->feature_menu);
    g_array_set_size(w->features, 0);
    add_choice(w->feature_menu, text);
    choose(w->feature_menu, 0);
    gtk_widget_set_sensitive(w->feature_menu, count > 0);
    g_free(text);
    g_free(title);
}
void ot_type_feature_item(OTWindow *w, uint32_t tag, int32_t required) {
    static const char *const names[][2] = {{"smcp", "Small caps"}, {"c2sc", "Capitals to small caps"}, {"kern", "Kerning"}, {"liga", "Standard ligatures"},
        {"dlig", "Discretionary ligatures"}, {"frac", "Fractions"}, {"calt", "Contextual alternates"}, {"rlig", "Required ligatures"}, {"init", "Initial forms"},
        {"medi", "Medial forms"}, {"fina", "Final forms"}, {"isol", "Isolated forms"}, {"mark", "Mark positioning"}, {"mkmk", "Mark to mark"}, {"ccmp", "Glyph composition"},
        {"locl", "Localized forms"}, {"tnum", "Tabular figures"}, {"onum", "Oldstyle figures"}};
    OTFeature kept = {.required = required != 0};
    tag_text(tag, kept.tag);
    g_array_append_val(w->features, kept);
    const char *name = known_name(kept.tag, names, G_N_ELEMENTS(names));
    char *title = name ? g_strdup_printf("%s (%s)%s", name, kept.tag, required ? " (required)" : "") : g_strdup_printf("%s%s", kept.tag, required ? " (required)" : "");
    add_choice(w->feature_menu, title);
    g_free(title);
}
int32_t ot_type_face_index(OTWindow *w) { return chosen(w->faces); }
int32_t ot_type_preset_index(OTWindow *w) { return chosen(w->presets) - 2; }
double ot_type_value(OTWindow *w, int32_t which) { return value_of(g_ptr_array_index(w->sliders, which)); }
int32_t ot_type_feature(OTWindow *w, uint8_t *bytes, int32_t capacity) {
    const char *text = gtk_editable_get_text(GTK_EDITABLE(w->feature));
    return strlen(text) > (size_t)MAX(0, capacity) ? -1 : give(text, bytes, capacity);
}
int32_t ot_input(OTWindow *w, uint8_t *bytes, int32_t capacity) {
    char *text = whole_text(w);
    int32_t length = strlen(text) > (size_t)MAX(0, capacity) ? -1 : give(text, bytes, capacity);
    g_free(text);
    return length;
}
void ot_set_input(OTWindow *w, const uint8_t *bytes, int32_t length) {
    char *text = string(bytes, length);
    /* Text from outside starts over, and its edits cannot be undone. */
    ++quiet;
    gtk_text_buffer_begin_irreversible_action(w->text);
    gtk_text_buffer_set_text(w->text, text, -1);
    gtk_text_buffer_end_irreversible_action(w->text);
    GtkTextIter start;
    gtk_text_buffer_get_start_iter(w->text, &start);
    gtk_text_buffer_place_cursor(w->text, &start);
    --quiet;
    w->scroll = 0;
    choose(w->samples, sample_shown(w));
    g_ptr_array_set_size(w->edits, 0);
    w->events |= OT_CHANGED | OT_TEXT | OT_RESET_TEXT;
    g_free(text);
}
void ot_status(OTWindow *w, const uint8_t *bytes, int32_t length) { char *text = string(bytes, length); set_label(w->status, text); g_free(text); }
double ot_width(OTWindow *w) { return gtk_widget_get_width(w->preview); }
double ot_height(OTWindow *w) { return gtk_widget_get_height(w->preview); }
double ot_size(OTWindow *w) { return round(value_of(w->size)); }
static void unturned(OTWindow *w, double *x, double *y) {
    double turn = value_of(w->effects[OT_ROTATE]) * G_PI / 180, across = w->pointer_x - ot_width(w) / 2, down = w->pointer_y - ot_height(w) / 2;
    *x = turn == 0 ? w->pointer_x : across * cos(turn) + down * sin(turn) + ot_width(w) / 2;
    *y = turn == 0 ? w->pointer_y : down * cos(turn) - across * sin(turn) + ot_height(w) / 2;
}
double ot_pointer_x(OTWindow *w) { double x, y; unturned(w, &x, &y); return x; }
double ot_pointer_y(OTWindow *w) { double x, y; unturned(w, &x, &y); return y; }
void ot_rect(OTWindow *w, double x, double y, double width, double height, int32_t selection) {
    graphene_rect_t box = GRAPHENE_RECT_INIT((float)x, (float)y, (float)width, (float)height);
    if (selection) g_array_append_val(w->selection, box); else { g_array_set_size(w->selection, 0); w->caret = box; }
    gtk_widget_queue_draw(w->preview);
}
void ot_glyphs_clear(OTWindow *w) { g_ptr_array_set_size(w->marks, 0); gtk_widget_queue_draw(w->preview); }
void ot_glyph(OTWindow *w, double x, double y, int32_t glyph, int32_t start, int32_t end) {
    OTMark *mark = g_new(OTMark, 1);
    *mark = (OTMark){x, y, start < end ? g_strdup_printf("%d [%d–%d]", glyph, start, end) : g_strdup_printf("%d", glyph)};
    g_ptr_array_add(w->marks, mark);
}
void ot_show(OTWindow *w, const uint8_t *rgba, int32_t width, int32_t height) {
    if (!rgba || width <= 0 || height <= 0) return;
    cairo_surface_t *made = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, width, height);
    if (cairo_surface_status(made) != CAIRO_STATUS_SUCCESS) { cairo_surface_destroy(made); return; }
    uint8_t *to = cairo_image_surface_get_data(made);
    int stride = cairo_image_surface_get_stride(made);
    for (int32_t y = 0; y < height; ++y) {
        const uint8_t *from = rgba + (size_t)y * (size_t)width * 4;
        uint32_t *line = (uint32_t *)(void *)(to + (size_t)y * (size_t)stride);
        for (int32_t x = 0; x < width; ++x, from += 4) line[x] = (uint32_t)from[3] << 24 | (uint32_t)from[0] << 16 | (uint32_t)from[1] << 8 | from[2];
    }
    cairo_surface_mark_dirty(made);
    if (w->bitmap) cairo_surface_destroy(w->bitmap);
    w->bitmap = made;
    w->bitmap_width = ot_width(w);
    w->bitmap_height = ot_height(w);
    gtk_widget_queue_draw(w->preview);
}

OTGPU *ot_gpu_create(void) { return NULL; }
void ot_gpu_close(OTGPU *gpu) { (void)gpu; }
void ot_gpu_reset(OTGPU *gpu) { (void)gpu; }
int32_t ot_gpu_page(OTGPU *gpu, int32_t w, int32_t h, int32_t color) { (void)gpu; (void)w; (void)h; (void)color; return -1; }
int32_t ot_gpu_tile(OTGPU *gpu, int32_t page, int32_t x, int32_t y, int32_t w, int32_t h, const uint8_t *pixels) {
    (void)gpu; (void)page; (void)x; (void)y; (void)w; (void)h; (void)pixels;
    return -1;
}
int32_t ot_gpu_quad(OTGPU *gpu, int32_t page, int32_t x, int32_t y, int32_t w, int32_t h, int32_t u, int32_t v, uint32_t rgba) {
    (void)gpu; (void)page; (void)x; (void)y; (void)w; (void)h; (void)u; (void)v; (void)rgba;
    return -1;
}
int32_t ot_gpu_draw(OTGPU *gpu, int32_t w, int32_t h, int32_t dx, int32_t dy, uint8_t *rgba) {
    (void)gpu; (void)w; (void)h; (void)dx; (void)dy; (void)rgba;
    return -1;
}
