#include "../native/linux/inspector.c"
#include "window_input_linux.h"

static OTWindow *app;
static uint8_t bytes[256];
static int32_t start, end;
#define EXPECT(condition) do { if (!(condition)) { fprintf(stderr, "line %d: %s (hint \"%s\", edit %d to %d)\n", __LINE__, #condition, shown(app->hint), start, end); return 1; } } while (0)
#define TEXT(value) (const uint8_t *)value, (int32_t)strlen(value)

static const char *shown(GtkWidget *label_shown) { return gtk_label_get_text(GTK_LABEL(label_shown)); }
static const char *readout(GtkWidget *control) { return shown(readout_of(control)); }
static const char *item_shown(GtkWidget *menu) { return chosen(menu) < 0 ? "" : gtk_string_list_get_string(items_of(menu), (guint)chosen(menu)); }
static gboolean has_event(int32_t flag) {
    for (int i = 0; i < 12; ++i) if (ot_poll(app) & flag) return TRUE;
    return FALSE;
}
static void quieten(void) { for (int i = 0; i < 4; ++i) { settle(); ot_poll(app); } while (ot_edit(app, &start, &end, bytes, sizeof bytes) != -1) {} }
static gboolean takes(int32_t from, int32_t to, const char *text) {
    int32_t length = ot_edit(app, &start, &end, bytes, sizeof bytes);
    return length == (int32_t)strlen(text) && start == from && end == to && !memcmp(bytes, text, strlen(text));
}
static gboolean edits_match(const char *before) {
    GString *source = g_string_new(before);
    int32_t length;
    while ((length = ot_edit(app, &start, &end, bytes, sizeof bytes)) >= 0) {
        if (start < 0 || end < start || (gsize)end > source->len) { g_string_free(source, TRUE); return FALSE; }
        g_string_erase(source, start, end - start);
        g_string_insert_len(source, start, (const char *)bytes, length);
    }
    char *now = whole_text(app);
    gboolean same = length == -1 && !strcmp(source->str, now);
    g_free(now);
    g_string_free(source, TRUE);
    return same;
}
static void pick(GtkWidget *menu, guint item) { gtk_drop_down_set_selected(GTK_DROP_DOWN(menu), item); }
static void slide(GtkWidget *control, double value) { gtk_range_set_value(GTK_RANGE(control), value); }
static void paint_well(GtkWidget *well, float red, float green, float blue, float alpha) {
    gtk_color_dialog_button_set_rgba(GTK_COLOR_DIALOG_BUTTON(well), &(GdkRGBA){red, green, blue, alpha});
}
static void press_reset(void) { g_signal_emit_by_name(part(gtk_stack_get_visible_child(GTK_STACK(app->panels)), GTK_TYPE_BUTTON, "Reset"), "clicked"); }
static gboolean has_path(const char *wanted, int32_t kind_wanted) {
    int32_t kind = -1, length = ot_take_file(app, &kind, bytes, sizeof bytes);
    return length == (int32_t)strlen(wanted) && kind == kind_wanted && !memcmp(bytes, wanted, strlen(wanted));
}

static int check_text(void) {
    const char *mixed = "Скопје 北京 عثمانلی";
    ot_add_sample(app, TEXT("Mixed scripts"), TEXT(mixed));
    EXPECT(gtk_widget_get_visible(app->hollow));
    ot_set_input(app, TEXT(mixed));
    EXPECT(chosen(app->samples) == 1 && !gtk_widget_get_visible(app->hollow));
    EXPECT(ot_input(app, bytes, sizeof bytes) == (int32_t)strlen(mixed) && !memcmp(bytes, mixed, strlen(mixed)) && has_event(OT_RESET_TEXT));
    EXPECT(ot_input(app, bytes, 4) == -1);
    /* Two equal letters with a character of four bytes between them. Offsets are in UTF-8, from before each edit. */
    const char *repeated = "ب😀تبب";
    ot_set_input(app, TEXT(repeated));
    EXPECT(!gtk_text_buffer_get_can_undo(app->text));
    quieten();
    ot_set_selection(app, 8, 10);
    EXPECT(!has_event(OT_SELECT));
    ot_selection(app, &start, &end);
    EXPECT(start == 8 && end == 10);
    gtk_widget_grab_focus(app->input);
    type(0, 0, 'x');
    EXPECT(has_event(OT_TEXT) && takes(8, 10, "") && takes(8, 8, "x") && chosen(app->samples) == 0);
    ot_set_selection(app, 2, 6);
    type(0, 0, GDK_KEY_Delete);
    EXPECT(has_event(OT_TEXT) && takes(2, 6, ""));
    type(GDK_KEY_Control_L, 0, 'z');
    EXPECT(has_event(OT_TEXT) && takes(2, 2, "😀"));
    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, 'z');
    EXPECT(has_event(OT_TEXT) && takes(2, 6, ""));
    ot_set_input(app, TEXT("ab"));
    quieten();
    type(GDK_KEY_Control_L, 0, 'a');
    EXPECT(has_event(OT_SELECT));
    type(GDK_KEY_Control_L, 0, 'c');
    type(0, 0, GDK_KEY_End);
    type(GDK_KEY_Control_L, 0, 'v');
    settle();
    EXPECT(edits_match("ab") && gtk_text_buffer_get_char_count(app->text) == 4);
    type(GDK_KEY_Shift_L, 0, GDK_KEY_Home);
    settle();
    ot_selection(app, &start, &end);
    EXPECT(start == 0 && end == 4);
    type(0, 0, GDK_KEY_Return);
    type(0, 0, GDK_KEY_Tab);
    settle();
    EXPECT(edits_match("abab") && ot_input(app, bytes, sizeof bytes) == 2 && !memcmp(bytes, "\n\t", 2));
    ot_set_input(app, TEXT(repeated));
    ot_set_selection(app, 6, 10);
    ot_set_selection(app, 3, 10);
    ot_selection(app, &start, &end);
    EXPECT(start == 6 && end == 10);
    ot_set_input(app, TEXT("ab"));
    quieten();
    ot_set_selection(app, 1, 1);
    ot_insert_object(app);
    EXPECT(has_event(OT_TEXT) && takes(1, 1, "\xef\xbf\xbc"));
    EXPECT(ot_input(app, bytes, sizeof bytes) == 5 && !memcmp(bytes, "a\xef\xbf\xbc" "b", 5));
    type(GDK_KEY_Control_L, 0, 'a');
    type(0, 0, GDK_KEY_BackSpace);
    settle();
    EXPECT(gtk_widget_get_visible(app->hollow));
    pick(app->samples, 1);
    EXPECT(has_event(OT_RESET_TEXT) && ot_input(app, bytes, sizeof bytes) == (int32_t)strlen(mixed));
    pick(app->samples, 0);
    EXPECT(chosen(app->samples) == 1 && !has_event(OT_RESET_TEXT));
    return 0;
}
static int check_preview(void) {
    ot_set_input(app, TEXT("abc"));
    quieten();
    point(app->preview, 30, 45);
    button_event(1, TRUE);
    EXPECT(has_event(OT_CLICK) && fabs(ot_pointer_x(app) - 30) < 1 && fabs(ot_pointer_y(app) - 45) < 1);
    point(app->preview, 80, 60);
    EXPECT(has_event(OT_DRAG) && fabs(ot_pointer_x(app) - 80) < 1 && fabs(ot_pointer_y(app) - 60) < 1);
    button_event(1, FALSE);
    quieten();
    point(app->preview, 40, 50);
    button_event(1, TRUE);
    point(app->preview, 90, 50);
    settle();
    int32_t first = ot_poll(app);
    EXPECT(first & OT_CLICK && !(first & OT_DRAG) && fabs(ot_pointer_x(app) - 40) < 1);
    EXPECT(has_event(OT_DRAG) && fabs(ot_pointer_x(app) - 90) < 1);
    button_event(1, FALSE);
    quieten();
    static const guint arrows[] = {GDK_KEY_Left, GDK_KEY_Right, GDK_KEY_Up, GDK_KEY_Down};
    static const int32_t flags[] = {OT_LEFT, OT_RIGHT, OT_UP, OT_DOWN};
    for (int i = 0; i < 4; ++i) {
        type(0, 0, arrows[i]);
        type(GDK_KEY_Shift_L, 0, arrows[i]);
        settle();
        first = ot_poll(app);
        EXPECT(first & flags[i] && !(first & OT_EXTEND));
        first = ot_poll(app);
        EXPECT(first & flags[i] && first & OT_EXTEND);
    }
    EXPECT(gtk_widget_has_focus(app->preview));
    ot_set_selection(app, 1, 2);
    type(0, 0, 'x');
    type(0, 0, 'y');
    EXPECT(has_event(OT_TEXT));
    settle();
    EXPECT(edits_match("abc") && ot_input(app, bytes, sizeof bytes) == 4 && !memcmp(bytes, "axyc", 4));
    click(app->preview);
    type(GDK_KEY_Control_L, 0, 'z');
    settle();
    EXPECT(ot_input(app, bytes, sizeof bytes) < 4 || memcmp(bytes, "axyc", 4));
    /* With readings on, the preview and the field differ. */
    click(app->preview);
    turn(app->ruby, TRUE);
    quieten();
    type(0, 0, 'q');
    settle();
    EXPECT(ot_edit(app, &start, &end, bytes, sizeof bytes) == -1);
    turn(app->ruby, FALSE);
    ot_scroll_to(app, 90);
    EXPECT(has_event(OT_CHANGED) && ot_scroll(app, 200) == 90 && ot_scroll(app, 40) == 40 && ot_scroll(app, -5) == 0);
    point(app->preview, 50, 50);
    button_event(5, TRUE);
    button_event(5, FALSE);
    EXPECT(has_event(OT_CHANGED) && ot_scroll(app, 1000) > 10);
    button_event(4, TRUE);
    button_event(4, FALSE);
    EXPECT(has_event(OT_CHANGED) && ot_scroll(app, 1000) == 0);
    ot_set_writing_mode(app, 1);
    button_event(6, TRUE);
    button_event(6, FALSE);
    settle();
    EXPECT(ot_scroll(app, 1000) > 10);
    ot_set_writing_mode(app, 0);
    ot_scroll_to(app, 0);
    EXPECT(ot_scale(app) == 1);
    slide(app->effects[OT_ROTATE], 90);
    point(app->preview, round(ot_width(app) / 2), round(ot_height(app) / 2) + 40);
    button_event(1, TRUE);
    button_event(1, FALSE);
    EXPECT(has_event(OT_CLICK) && fabs(ot_pointer_x(app) - ot_width(app) / 2 - 40) < 1.1 && fabs(ot_pointer_y(app) - ot_height(app) / 2) < 1.1);
    slide(app->effects[OT_ROTATE], 0);
    int wide = (int)ot_width(app), high = (int)ot_height(app);
    uint8_t *red = g_malloc((gsize)wide * (gsize)high * 4);
    for (int i = 0; i < wide * high * 4; ++i) red[i] = i % 4 == 0 || i % 4 == 3 ? 255 : 0;
    ot_show(app, red, wide, high);
    g_free(red);
    ot_rect(app, 0, 0, 1, 20, 0);
    ot_rect(app, 0, 0, 20, 20, 1);
    ot_glyphs_clear(app);
    for (int i = 0; i < 40; ++i) ot_glyph(app, 100 + i % 3, 100, i, i, i + 1);
    turn(app->origins, TRUE);
    cairo_surface_t *picture = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 200, 200);
    cairo_t *c = cairo_create(picture);
    draw_preview(GTK_DRAWING_AREA(app->preview), c, 200, 200, app);
    cairo_destroy(c);
    cairo_surface_flush(picture);
    const uint32_t *pixels = (const uint32_t *)(const void *)cairo_image_surface_get_data(picture);
    int stride = cairo_image_surface_get_stride(picture) / 4;
    EXPECT(pixels[60 * stride + 60] == 0xffff0000 && pixels[10 * stride + 10] != 0xffff0000 && pixels[10 * stride] != pixels[10 * stride + 10]);
    cairo_surface_destroy(picture);
    turn(app->origins, FALSE);
    settle();
    EXPECT((ot_text_color(app) & 255) > 0);
    return 0;
}
static int check_settings(void) {
    EXPECT(ot_size(app) == 72 && !strcmp(shown(app->size_value), "72 px"));
    slide(app->size, 84.8);
    EXPECT(ot_size(app) == 85 && !strcmp(shown(app->size_value), "85 px") && has_event(OT_CHANGED));
    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, '=');
    settle();
    EXPECT(ot_size(app) == 89);
    type(GDK_KEY_Control_L, 0, '-');
    settle();
    EXPECT(ot_size(app) == 85);
    int32_t on = 0;
    EXPECT(ot_alignment(app) == 0 && ot_style(app, &on) == 0 && on == 0);
    type(GDK_KEY_Control_L, 0, 'i');
    ot_set_style(app, OT_BOLD, 0, 0);
    EXPECT(has_event(OT_STYLE));
    ot_set_style(app, OT_BOLD, 0, 0);
    EXPECT(ot_style(app, &on) == OT_ITALIC && on == (OT_BOLD | OT_ITALIC) && ot_style(app, &on) == 0);
    ot_set_style(app, OT_UNDERLINE, 0, 0);
    EXPECT(ot_style(app, &on) == 0 && on == OT_UNDERLINE);
    click(app->styles[0]);
    EXPECT(has_event(OT_STYLE) && ot_style(app, &on) == OT_BOLD && on == (OT_BOLD | OT_UNDERLINE));
    ot_set_style(app, 0, 0, 0);
    quieten();
    click(app->alignments[2]);
    EXPECT(has_event(OT_CHANGED) && ot_alignment(app) == 2);
    ot_set_justify(app, 2);
    EXPECT(ot_justify(app) == 2 && ot_writing_mode(app) == 0);
    pick(app->writing_mode, 2);
    EXPECT(has_event(OT_CHANGED) && ot_writing_mode(app) == 2);
    ot_summary(app, 2, 14, 1, 0, 0);
    EXPECT(!strcmp(shown(app->summary), "2 columns   ·   14 glyphs   ·   CPU") && !strcmp(shown(app->hint), "1 missing glyph. Try a different sample or load another font."));
    ot_set_writing_mode(app, 0);
    ot_summary(app, 1, 1, 0, 1, 0);
    EXPECT(!strcmp(shown(app->summary), "1 line   ·   1 glyph   ·   CPU") && g_str_has_prefix(shown(app->hint), "Some text is outside"));
    const uint8_t name[] = {0, 'T', 0, 'e', 0, 's', 0, 't'};
    ot_type_face(app, name, sizeof name);
    ot_type_face(app, name, sizeof name);
    ot_type_reset(app);
    ot_set_writing_mode(app, 1);
    ot_context(app, 1, 0x61726162, 1, 8, 2);
    EXPECT(ot_preferred_face(app) == 0 && !strcmp(shown(app->fallback), "Fallback font") && !strcmp(shown(app->font_name), "Test") &&
        !strcmp(shown(app->script_name), "Arabic") && !strcmp(shown(app->direction), "Top to bottom") && !strcmp(shown(app->position), "2–8") &&
        !strcmp(gtk_button_get_label(GTK_BUTTON(app->apply)), "Apply to selection"));
    pick(app->preferred, 1);
    EXPECT(has_event(OT_FACE) && ot_preferred_face(app) == 1 && ot_type_face_index(app) == 1);
    ot_set_writing_mode(app, 0);
    ot_context(app, 1, 0x61726162, 1, 8, 8);
    EXPECT(!strcmp(shown(app->direction), "Right to left") && !strcmp(shown(app->position), "8") && !*shown(app->fallback) &&
        !strcmp(gtk_button_get_label(GTK_BUTTON(app->apply)), "Apply to all"));
    ot_preview_error(app, TEXT("Layout failed"));
    EXPECT(!strcmp(shown(app->hint), "Layout failed") && !strcmp(shown(app->direction), "—") && !app->bitmap);
    return 0;
}
static int check_type(void) {
    double before = ot_width(app);
    ot_context(app, 0, 0x61726162, 1, 0, 0);
    click(app->openers[PANEL_TYPE]);
    settle();
    EXPECT(app->panel == PANEL_TYPE && gtk_widget_get_mapped(app->language) && fabs(ot_width(app) - before) < 2);
    EXPECT(ot_type_face_index(app) == 0 && has_event(OT_FACE));
    ot_set_language(app, TEXT("tr"));
    EXPECT(ot_language(app, bytes, sizeof bytes) == -1);
    click(app->language);
    type(0, 0, GDK_KEY_Return);
    settle();
    EXPECT(ot_language(app, bytes, sizeof bytes) == -1);
    type(GDK_KEY_Control_L, 0, 'a');
    type_all("ota");
    type(0, 0, ' ');
    quieten();
    EXPECT(ot_language(app, bytes, sizeof bytes) == -1);
    click(app->feature);
    EXPECT(has_event(OT_CHANGED) && ot_language(app, bytes, sizeof bytes) == 3 && !memcmp(bytes, "ota", 3));
    gtk_widget_activate_action(app->language, "ot.language", "s", "zh-Hant");
    EXPECT(has_event(OT_CHANGED) && ot_language(app, bytes, sizeof bytes) == 7 && !memcmp(bytes, "zh-Hant", 7));
    pick(app->hinting, 2);
    EXPECT(has_event(OT_CHANGED) && ot_hinting(app) == 2);
    ot_set_hinting(app, 0);
    EXPECT(!gtk_widget_get_visible(app->variations));
    const uint8_t name[] = {0, 'T', 0, 'h', 0, 'i', 0, 'n'};
    ot_type_preset(app, name, sizeof name);
    ot_type_axis(app, 0x77676874, 200, 900, 400);
    EXPECT(gtk_widget_get_visible(app->variations) && ot_type_value(app, 0) == 400 && !strcmp(readout(g_ptr_array_index(app->sliders, 0)), "400"));
    pick(app->presets, 2);
    EXPECT(has_event(OT_PRESET) && ot_type_preset_index(app) == 0);
    slide(g_ptr_array_index(app->sliders, 0), 675);
    EXPECT(has_event(OT_AXES) && ot_type_value(app, 0) == 675 && ot_type_preset_index(app) == -2 && !strcmp(readout(g_ptr_array_index(app->sliders, 0)), "675"));
    ot_type_select_preset(app, 0);
    EXPECT(!has_event(OT_PRESET) && !strcmp(item_shown(app->presets), "Thin"));
    ot_type_feature_list(app, 0x6c61746e, 0, 2);
    ot_type_feature_item(app, 0x726c6967, 1);
    ot_type_feature_item(app, 0x736d6370, 0);
    EXPECT(gtk_widget_get_sensitive(app->feature_menu) && item_count(app->feature_menu) == 3 && !strcmp(item_shown(app->feature_menu), "Choose a feature for Latin (latn)"));
    pick(app->feature_menu, 1);
    EXPECT(!*gtk_editable_get_text(GTK_EDITABLE(app->feature)) && chosen(app->feature_menu) == 0 && strstr(shown(app->status), "rlig"));
    pick(app->feature_menu, 2);
    EXPECT(!strcmp(gtk_editable_get_text(GTK_EDITABLE(app->feature)), "smcp=1") && chosen(app->feature_menu) == 0);
    quieten();
    click(app->feature);
    type(0, 0, GDK_KEY_Return);
    EXPECT(has_event(OT_FEATURE) && ot_type_feature(app, bytes, sizeof bytes) == 6 && !memcmp(bytes, "smcp=1", 6));
    ot_status(app, TEXT("Changed"));
    EXPECT(!strcmp(shown(app->status), "Changed"));
    ot_type_feature_list(app, 0x64657632, 0x48494e20, 0);
    EXPECT(!gtk_widget_get_sensitive(app->feature_menu) && !strcmp(item_shown(app->feature_menu), "No features for Devanagari (dev2) / HIN "));
    type(0, 0, GDK_KEY_Escape);
    settle();
    EXPECT(app->panel < 0 && !gtk_widget_get_mapped(app->side) && fabs(ot_width(app) - before) < 2 && gtk_widget_has_focus(app->input));
    return 0;
}
static int check_paragraph(void) {
    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, 'p');
    settle();
    EXPECT(app->panel == PANEL_PARAGRAPH && gtk_widget_get_mapped(app->spacing[0]) && is_on(app->openers[PANEL_PARAGRAPH]));
    slide(app->spacing[0], 3.3);
    EXPECT(has_event(OT_CHANGED) && ot_spacing(app, 0) == 3.5 && !strcmp(readout(app->spacing[0]), "3.5 px") && !strcmp(readout(app->spacing[5]), "Auto"));
    slide(app->spacing[4], -30.2);
    slide(app->spacing[5], 64);
    pick(app->line_limit, 2);
    pick(app->overflow, 1);
    pick(app->punctuation, 1);
    pick(app->line_breaks, 2);
    pick(app->direction2, 2);
    gtk_check_button_set_active(GTK_CHECK_BUTTON(app->autospace), TRUE);
    gtk_check_button_set_active(GTK_CHECK_BUTTON(app->ruby), TRUE);
    EXPECT(has_event(OT_CHANGED) && ot_spacing(app, 4) == -30 && ot_spacing(app, 5) == 64 && ot_max_lines(app) == 2 && ot_clip(app) && ot_punctuation(app) == 1 &&
        ot_line_breaks(app) == 2 && ot_direction(app) == 2 && ot_autospace(app) && ot_ruby(app) && ot_palette(app) == 0);
    static const char *const lists[] = {"120, 240.5", "240 120", "12px", "0", "nan", "  40;80 ,"};
    static const int counts[] = {2, 0, 0, 0, 0, 2};
    for (guint i = 0; i < G_N_ELEMENTS(lists); ++i) {
        gtk_editable_set_text(GTK_EDITABLE(app->tab_stops), lists[i]);
        int found = 0;
        while (ot_tab_stop(app, found) >= 0) ++found;
        EXPECT(found == counts[i] && has_event(OT_CHANGED) && gtk_widget_has_css_class(app->tab_stops, "error") == !counts[i]);
    }
    EXPECT(ot_tab_stop(app, 1) == 80 && !ot_hyphenate(app));
    add_file(app, "/tmp/words.tex", 2);
    EXPECT(has_event(OT_FILES) && has_path("/tmp/words.tex", 2));
    ot_file_result(app, 0, 0);
    EXPECT(ot_hyphenate(app) && !strcmp(item_shown(app->hyphens), "words.tex") && item_count(app->hyphens) == 3);
    add_file(app, "/tmp/other.tex", 2);
    EXPECT(has_path("/tmp/other.tex", 2));
    ot_file_result(app, 0, 0);
    EXPECT(ot_hyphenate(app) && !strcmp(item_shown(app->hyphens), "other.tex") && item_count(app->hyphens) == 3);
    pick(app->hyphens, 0);
    EXPECT(!ot_hyphenate(app));
    ot_palettes(app, 3);
    EXPECT(gtk_widget_get_visible(app->palette_row) && ot_palette(app) == 0);
    pick(app->palette, 2);
    EXPECT(ot_palette(app) == 2);
    quieten();
    press_reset();
    settle();
    EXPECT(has_event(OT_CHANGED) && ot_spacing(app, 0) == 0 && ot_spacing(app, 4) == 0 && ot_spacing(app, 5) == 0 && ot_max_lines(app) == 0 && !ot_clip(app) &&
        ot_tab_stop(app, 0) < 0 && ot_punctuation(app) == 0 && ot_line_breaks(app) == 0 && ot_direction(app) == 0 && !ot_autospace(app) && !ot_ruby(app) && ot_palette(app) == 0);
    return 0;
}
static int check_looks(void) {
    click(app->openers[PANEL_EFFECTS]);
    EXPECT(app->panel == PANEL_EFFECTS && !is_on(app->openers[PANEL_PARAGRAPH]) && gtk_widget_get_mapped(app->fill));
    GtkWidget *first = app->colors[OT_FILL_COLOR], *second = app->colors[OT_SECOND_COLOR];
    EXPECT(ot_fill(app) == 0 && ot_box(app) == 0 && ot_effect(app, OT_GLOW) == 0 && !gtk_widget_get_sensitive(first) && !gtk_widget_get_sensitive(second));
    pick(app->fill, 1);
    EXPECT(has_event(OT_CHANGED) && ot_fill(app) == 1 && gtk_widget_get_sensitive(first) && !gtk_widget_get_sensitive(second));
    pick(app->fill, 2);
    paint_well(first, 1, 0.2f, 0, 0.6f);
    slide(app->effects[OT_ANGLE], 44.7);
    EXPECT(has_event(OT_CHANGED) && gtk_widget_get_sensitive(second) && ot_effect_color(app, OT_FILL_COLOR) == 0xff330099 && ot_effect(app, OT_ANGLE) == 45 && !strcmp(readout(app->effects[OT_ANGLE]), "45°"));
    slide(app->effects[OT_OUTLINE], 2.4);
    pick(app->box, 2);
    pick(app->fill, 3);
    EXPECT(ot_effect(app, OT_OUTLINE) == 2.5 && ot_box(app) == 2 && gtk_widget_get_sensitive(app->effects[OT_PADDING]) && gtk_widget_get_visible(app->colors[OT_MIDDLE_COLOR]));
    EXPECT(!gtk_widget_get_sensitive(app->highlight_mode));
    slide(app->highlight, 40.2);
    pick(app->highlight_mode, 1);
    EXPECT(has_event(OT_CHANGED) && ot_highlight(app) == 0.4 && !strcmp(readout(app->highlight), "40%") && ot_highlight_mode(app) == 1 && gtk_widget_get_sensitive(app->colors[OT_HIGHLIGHT_COLOR]));
    press_reset();
    settle();
    EXPECT(ot_fill(app) == 0 && ot_box(app) == 0 && ot_effect(app, OT_OUTLINE) == 0 && ot_effect(app, OT_ANGLE) == 90 && ot_highlight(app) == 0 && ot_highlight_mode(app) == 0 && ot_effect_color(app, OT_FILL_COLOR) == 0xffc23cff);

    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, 'c');
    settle();
    EXPECT(app->panel == PANEL_CHARACTERS);
    int32_t on = 0;
    ot_style(app, &on);
    ot_set_style(app, 0, 0, 0);
    pick(app->line_style, 4);
    EXPECT(has_event(OT_STYLE) && ot_style(app, &on) == (OT_LINE_MASK | OT_UNDERLINE) && on == (4 << OT_LINE_SHIFT | OT_UNDERLINE));
    paint_well(app->colors[OT_UNDERLINE_COLOR], 0, 1, 0, 1);
    EXPECT(ot_style(app, &on) & OT_LINE_COLORED && on & OT_LINE_COLORED && ot_effect_color(app, OT_UNDERLINE_COLOR) == 0x00ff00ff);
    pick(app->raise, 1);
    pick(app->emphasis, 5);
    gtk_check_button_set_active(GTK_CHECK_BUTTON(app->emphasis_open), TRUE);
    const int32_t marks = OT_EMPHASIS_MASK | OT_OPEN | OT_EMPHASIS_COLORED;
    EXPECT(ot_style(app, &on) == (OT_POSITION_MASK | marks) && (on & (OT_POSITION_MASK | marks)) == (1 << OT_POSITION_SHIFT | 5 << OT_EMPHASIS_SHIFT | OT_OPEN));
    const int32_t all = OT_BOLD | 2 << OT_LINE_SHIFT | 2 << OT_POSITION_SHIFT | 3 << OT_EMPHASIS_SHIFT | OT_OPEN | 3 << OT_DIGITS_SHIFT | OT_COMBINE | OT_LINE_COLORED | OT_EMPHASIS_COLORED;
    ot_set_style(app, all, 0x112233ff, 0x445566ff);
    EXPECT(ot_style(app, &on) == 0 && on == all && ot_effect_color(app, OT_UNDERLINE_COLOR) == 0x112233ff && ot_effect_color(app, OT_EMPHASIS_COLOR) == 0x445566ff);
    on_clear_styles(NULL, app);
    EXPECT(ot_style(app, &on) == OT_STYLE_BITS && on == 0);
    ot_context(app, 0, 0x61726162, 0, 2, 2);
    EXPECT(!gtk_widget_get_sensitive(app->digits) && !gtk_widget_get_sensitive(app->combine));
    ot_set_writing_mode(app, 1);
    ot_context(app, 0, 0x61726162, 0, 2, 4);
    EXPECT(gtk_widget_get_sensitive(app->digits) && gtk_widget_get_sensitive(app->combine));
    ot_set_writing_mode(app, 0);

    click(app->openers[PANEL_SHAPE]);
    EXPECT(ot_path(app, bytes, sizeof bytes) == -1 && !gtk_widget_get_sensitive(app->path_field));
    for (guint i = 1; i < 4; ++i) { pick(app->shape, i); EXPECT(ot_path(app, bytes, sizeof bytes) >= 10 && bytes[0] == 'M'); }
    pick(app->shape, 4);
    click(app->path_field);
    type(GDK_KEY_Control_L, 0, 'a');
    type_all("m1");
    quieten();
    EXPECT(ot_path(app, bytes, sizeof bytes) == 2 && !memcmp(bytes, "m1", 2));
    ot_path_result(app, 1);
    EXPECT(gtk_widget_get_visible(app->path_note));
    press_reset();
    settle();
    EXPECT(ot_path(app, bytes, sizeof bytes) == -1 && !gtk_widget_get_visible(app->path_note));
    click(app->openers[PANEL_SHAPE]);
    EXPECT(app->panel < 0);
    return 0;
}
static int check_files(void) {
    int32_t kind = -1, format = -1;
    EXPECT(ot_take_file(app, &kind, bytes, sizeof bytes) == -1);
    GFile *files[] = {g_file_new_for_path("/tmp/a.TTF"), g_file_new_for_path("/tmp/b.txt"), g_file_new_for_path("/tmp/ü.otf")};
    GSList *list = NULL;
    for (int i = 2; i >= 0; --i) list = g_slist_prepend(list, files[i]);
    GValue dropped = G_VALUE_INIT;
    g_value_init(&dropped, GDK_TYPE_FILE_LIST);
    g_value_take_boxed(&dropped, gdk_file_list_new_from_list(list));
    EXPECT(on_drop(NULL, &dropped, 0, 0, app) && has_event(OT_FILES) && has_path("/tmp/a.TTF", 0) && has_path("/tmp/ü.otf", 0) && ot_take_file(app, &kind, bytes, sizeof bytes) == -1);
    g_value_unset(&dropped);
    g_slist_free_full(list, g_object_unref);
    click(app->add_font);
    settle();
    GtkWidget *popover = GTK_WIDGET(gtk_menu_button_get_popover(GTK_MENU_BUTTON(app->add_font)));
    GtkWidget *search = part(popover, GTK_TYPE_SEARCH_ENTRY, NULL), *found = part(popover, GTK_TYPE_LIST_VIEW, NULL);
    guint families = g_list_model_get_n_items(G_LIST_MODEL(app->families));
    EXPECT(gtk_widget_get_mapped(popover) && families > 0 && search && found);
    char *wanted = g_strdup(gtk_string_list_get_string(app->families, families / 2));
    type(0, 0, 'q');
    type(0, 0, ' ');
    settle();
    EXPECT(gtk_widget_get_mapped(popover) && !strcmp(gtk_editable_get_text(GTK_EDITABLE(search)), "q "));
    gtk_editable_set_text(GTK_EDITABLE(search), wanted);
    settle();
    GListModel *left = G_LIST_MODEL(gtk_list_view_get_model(GTK_LIST_VIEW(found)));
    EXPECT(g_list_model_get_n_items(left) >= 1 && (families == 1 || g_list_model_get_n_items(left) < families));
    GtkStringObject *top = g_list_model_get_item(left, 0);
    gtk_widget_grab_focus(search);
    type(0, 0, GDK_KEY_Return);
    settle();
    EXPECT(has_event(OT_FILES) && has_path(gtk_string_object_get_string(top), 1) && !gtk_widget_get_mapped(popover));
    g_object_unref(top);
    g_free(wanted);
    ot_file_result(app, 1, 0);
    EXPECT(has_event(OT_FACE) && ot_preferred_face(app) == 1 && ot_type_face_index(app) == 1);
    add_file(app, "/tmp/bad.ttf", 0);
    EXPECT(has_path("/tmp/bad.ttf", 0));
    ot_file_result(app, 0, 1);
    settle();
    EXPECT(window_beside(app->window));
    type(0, 0, GDK_KEY_Return);
    settle();
    EXPECT(!window_beside(app->window));
    static const guint openers[] = {'o', 'e'};
    quieten();
    for (int i = 0; i < 2; ++i) {
        type(GDK_KEY_Control_L, 0, openers[i]);
        for (int j = 0; j < 30 && !window_beside(app->window); ++j) settle();
        EXPECT(app->asking && window_beside(app->window));
        open_fonts(app);
        for (int j = 0; j < 5; ++j) settle();
        type(0, 0, GDK_KEY_Escape);
        for (int j = 0; j < 30 && (app->asking || window_beside(app->window)); ++j) settle();
        EXPECT(!app->asking && !window_beside(app->window) && !has_event(OT_FILES | OT_EXPORT));
    }
    EXPECT(ot_export(app, &format, bytes, sizeof bytes) == -1);
    static const char *const exports[] = {"/tmp/ü.png", "/tmp/ü.svg", "/tmp/ü.PDF"};
    for (int i = 0; i < 3; ++i) {
        export_to(app, exports[i]);
        EXPECT(has_event(OT_EXPORT) && ot_export(app, &format, bytes, sizeof bytes) == (int32_t)strlen(exports[i]) && !memcmp(bytes, exports[i], strlen(exports[i])) && format == i);
    }
    ot_export_result(app, NULL, 0);
    EXPECT(!strcmp(shown(app->hint), "Saved ü.PDF."));
    ot_export_result(app, TEXT("Disk full"));
    EXPECT(!strcmp(shown(app->hint), "Disk full") && gtk_widget_has_css_class(app->hint, "ot-error"));
    return 0;
}
int main(void) {
    if (!start_test()) return 2;
    app = ot_open();
    if (!app) return 1;
    settle();
    EXPECT(gtk_window_is_active(GTK_WINDOW(app->window)) && ot_width(app) > 600 && ot_height(app) > 400 && gtk_widget_has_focus(app->input));
    int least, height;
    gtk_widget_measure(app->window, GTK_ORIENTATION_HORIZONTAL, -1, &least, NULL, NULL, NULL);
    gtk_widget_measure(app->window, GTK_ORIENTATION_VERTICAL, -1, &height, NULL, NULL, NULL);
    if (least > 790 || height > 672) { fprintf(stderr, "the window needs %d x %d\n", least, height); return 1; }
    ot_set_gpu_shaping(app, 1);
    EXPECT(ot_gpu_shaping(app) == 1 && !ot_gpu_create());
    if (check_text() || check_preview() || check_settings() || check_type() || check_paragraph() || check_looks() || check_files()) return 1;
    gtk_widget_grab_focus(app->input);
    click(gtk_widget_get_first_child(app->bar));
    EXPECT(has_open_menu(app->bar));
    type(0, 0, GDK_KEY_Escape);
    settle();
    EXPECT(!has_open_menu(app->bar) && gtk_widget_has_focus(app->input));
    quieten();
    gtk_window_close(GTK_WINDOW(app->window));
    EXPECT(has_event(OT_QUIT) && gtk_widget_get_visible(app->window));
    type(GDK_KEY_Control_L, 0, 'q');
    EXPECT(has_event(OT_QUIT));
    ot_close(app);
    puts("inspector window events passed");
    return 0;
}
