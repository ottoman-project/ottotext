#include "../native/linux/ottofont.c"
#include "window_input_linux.h"

static OFWindow *app;
static int32_t kind, code, clicks, flags;
static double x, y, dx, dy;
static char text[256];

#define EXPECT(condition) do { if (!(condition)) { fprintf(stderr, "line %d: %s (kind %d, code %d, clicks %d, flags %d, at %g %g, by %g %g, text \"%s\")\n", \
    __LINE__, #condition, kind, code, clicks, flags, x, y, dx, dy, text); return 1; } } while (0)
#define TEXT(value) (const uint8_t *)value, (int32_t)strlen(value)

static gboolean next(void) {
    for (int i = 0; i < 12; ++i) {
        if (of_next(app, &kind, &code, &clicks, &flags, &x, &y, &dx, &dy)) {
            int32_t length = of_event_text(app, (uint8_t *)text, sizeof text - 1);
            text[length > 0 ? length : 0] = 0;
            if (kind != OF_RESIZE && kind != OF_HOVER) return TRUE;
            --i;
        } else of_wait(app, 0.02);
    }
    return FALSE;
}
static gboolean next_but_space(void) { do if (!next()) return FALSE; while (kind == OF_SPACE); return TRUE; }
static gboolean none(void) { return !next_but_space(); }
static const char *value(int field) { return gtk_editable_get_text(GTK_EDITABLE(app->fields[field])); }
static GtkWidget *front(void) { return window_beside(app->window); }

static int step, problems;
static gboolean write_kerning(gpointer data) {
    (void)data;
    GtkWidget *window = front(), *view = window ? part(window, GTK_TYPE_TEXT_VIEW, NULL) : NULL;
    if (!view || !gtk_window_is_active(GTK_WINDOW(window))) return ++step < 100 ? G_SOURCE_CONTINUE : G_SOURCE_REMOVE;
    GtkTextBuffer *buffer = gtk_text_view_get_buffer(GTK_TEXT_VIEW(view));
    type(GDK_KEY_Control_L, 0, 'f');
    settle();
    type_all("40");
    settle();
    GtkTextIter low, high;
    problems += !gtk_text_buffer_get_selection_bounds(buffer, &low, &high) || gtk_text_iter_get_offset(&low) != 5 || gtk_text_iter_get_offset(&high) != 7;
    type(0, 0, GDK_KEY_Escape);
    settle();
    type(GDK_KEY_Control_L, 0, GDK_KEY_End);
    type_all("ab");
    settle();
    problems += gtk_text_buffer_get_char_count(buffer) != 10;
    type(GDK_KEY_Control_L, 0, 'z');
    settle();
    problems += gtk_text_buffer_get_char_count(buffer) >= 10;
    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, 'z');
    settle();
    problems += gtk_text_buffer_get_char_count(buffer) != 10;
    type(GDK_KEY_Control_L, 0, GDK_KEY_Return);
    return G_SOURCE_REMOVE;
}
static gboolean leave_text(gpointer data) {
    (void)data;
    if (!front() || !gtk_window_is_active(GTK_WINDOW(front()))) return ++step < 100 ? G_SOURCE_CONTINUE : G_SOURCE_REMOVE;
    type(0, 0, GDK_KEY_Escape);
    return G_SOURCE_REMOVE;
}
static gboolean press_key(gpointer value_wanted) {
    if (!front()) return ++step < 100 ? G_SOURCE_CONTINUE : G_SOURCE_REMOVE;
    settle();
    type(0, 0, GPOINTER_TO_UINT(value_wanted));
    return G_SOURCE_REMOVE;
}
static gboolean press_button(gpointer label) {
    GtkWidget *found = front() ? part(front(), GTK_TYPE_BUTTON, label) : NULL;
    if (!found) return ++step < 100 ? G_SOURCE_CONTINUE : G_SOURCE_REMOVE;
    settle();
    gtk_widget_activate(found);
    return G_SOURCE_REMOVE;
}
static int32_t ask_save(void) {
    return of_ask(app, TEXT("Save the changes to this font?"), TEXT("Changes are lost if you don’t save them."), TEXT("Save"), TEXT("Cancel"), TEXT("Don’t Save"));
}

int main(void) {
    if (!start_test()) return 2;
    app = of_open(1);
    EXPECT(app);
    of_menu(app, TEXT("File"), TEXT("Open…"), 'o', OF_APPLE, 2);
    of_menu(app, TEXT("Edit"), TEXT("Undo"), 'z', OF_APPLE, 7);
    of_menu(app, TEXT("Edit"), TEXT("Redo"), 'z', OF_APPLE | OF_SHIFT, 8);
    of_menu(app, TEXT("Edit"), TEXT(""), 0, 0, 0);
    of_menu(app, TEXT("Edit"), TEXT("Cut"), 'x', OF_APPLE, 9);
    of_menu(app, TEXT("Edit"), TEXT("Copy"), 'c', OF_APPLE, 10);
    of_menu(app, TEXT("Edit"), TEXT("Paste"), 'v', OF_APPLE, 11);
    of_menu(app, TEXT("Edit"), TEXT("Delete"), 8, 0, 13);
    of_menu(app, TEXT("Edit"), TEXT("Select All"), 'a', OF_APPLE, 14);
    of_menu(app, TEXT("Outline"), TEXT("Smooth or Corner"), '\t', 0, 15);
    of_menu(app, TEXT("Outline"), TEXT("Tidy Up"), 't', OF_APPLE | OF_SHIFT, 16);
    of_menu(app, TEXT("View"), TEXT("Next Master"), ']', OF_APPLE | OF_OPTION, 17);
    of_menu(app, TEXT("View"), TEXT("Next Glyph"), ']', OF_APPLE, 18);
    of_menu(app, TEXT("View"), TEXT("Zoom In"), '=', OF_APPLE, 19);
    of_menu(app, TEXT("Tools"), TEXT("Pen"), 'p', 0, 24);
    of_tool(app, TEXT("cursorarrow"), TEXT("Select (V)"), 23);
    of_tool(app, TEXT("pencil.tip"), TEXT("Pen (P)"), 24);
    of_show(app);
    settle();
    EXPECT(gtk_window_is_active(GTK_WINDOW(app->window)) && of_width(app) > 400 && of_height(app) > 400);
    EXPECT(none());

    GtkWidget *canvas = app->canvas;
    point(canvas, 40, 60);
    button_event(1, TRUE);
    button_event(1, FALSE);
    EXPECT(next() && kind == OF_DOWN && x == 40 && y == 60 && clicks == 1 && !flags);
    EXPECT(next() && kind == OF_UP && clicks == 1);
    key(GDK_KEY_Shift_L, TRUE);
    button_event(1, TRUE);
    for (int i = 1; i <= 20; ++i) point(canvas, 40 + i * 3, 60 + i * 2);
    button_event(1, FALSE);
    key(GDK_KEY_Shift_L, FALSE);
    EXPECT(next() && kind == OF_DOWN && x == 40 && y == 60 && clicks == 2 && flags == OF_SHIFT);
    for (int i = 1; i <= 20; ++i) EXPECT(next() && kind == OF_DRAG && x == 40 + i * 3 && y == 60 + i * 2);
    EXPECT(next() && kind == OF_UP && x == 100 && y == 100);
    button_event(3, TRUE);
    button_event(3, FALSE);
    EXPECT(none());
    button_event(5, TRUE);
    button_event(5, FALSE);
    EXPECT(next() && kind == OF_SCROLL && dx == 0 && dy < 0);
    key(GDK_KEY_Control_L, TRUE);
    button_event(4, TRUE);
    button_event(4, FALSE);
    key(GDK_KEY_Control_L, FALSE);
    EXPECT(next() && kind == OF_SCROLL && dx == 0 && dy > 0 && flags == OF_APPLE);
    EXPECT(none());

    type(0, 0, 'p');
    EXPECT(next() && kind == OF_COMMAND && code == 24);
    type(0, 0, GDK_KEY_BackSpace);
    EXPECT(next() && kind == OF_COMMAND && code == 13);
    type(0, 0, GDK_KEY_Delete);
    EXPECT(next() && kind == OF_COMMAND && code == 13);
    type(0, 0, GDK_KEY_Tab);
    EXPECT(next() && kind == OF_COMMAND && code == 15);
    type(GDK_KEY_Shift_L, 0, GDK_KEY_Left);
    EXPECT(next() && kind == OF_ARROW && code == 0 && flags == OF_SHIFT);
    type(GDK_KEY_Control_L, 0, GDK_KEY_Up);
    EXPECT(next() && kind == OF_ARROW && code == 3 && flags == OF_APPLE);
    key(GDK_KEY_space, TRUE);
    for (int i = 0; i < 80; ++i) of_wait(app, 0.01);
    key(GDK_KEY_space, FALSE);
    EXPECT(next() && kind == OF_SPACE && code == 1);
    EXPECT(next() && kind == OF_SPACE && code == 0);
    type(GDK_KEY_Control_L, 0, 'z');
    EXPECT(next() && kind == OF_COMMAND && code == 7);
    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, 'z');
    EXPECT(next() && kind == OF_COMMAND && code == 8);
    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, 't');
    EXPECT(next() && kind == OF_COMMAND && code == 16);
    type(GDK_KEY_Control_L, 0, ']');
    EXPECT(next() && kind == OF_COMMAND && code == 18);
    type(GDK_KEY_Control_L, GDK_KEY_Alt_L, ']');
    EXPECT(next() && kind == OF_COMMAND && code == 17);
    type(GDK_KEY_Control_L, 0, '=');
    EXPECT(next() && kind == OF_COMMAND && code == 19);
    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, '=');
    EXPECT(next() && kind == OF_COMMAND && code == 19);
    EXPECT(none());
    click(g_ptr_array_index(app->buttons, 1));
    EXPECT(next() && kind == OF_COMMAND && code == 24);
    of_select_tool(app, 1);
    EXPECT(none() && gtk_toggle_button_get_active(g_ptr_array_index(app->buttons, 1)) && !gtk_toggle_button_get_active(g_ptr_array_index(app->buttons, 0)));

    of_set_field(app, OF_WIDTH, TEXT("600"), 1);
    EXPECT(!strcmp(value(OF_WIDTH), "600"));
    click(app->fields[OF_WIDTH]);
    EXPECT(app->focus != canvas);
    point(canvas, 200, 200);
    button_event(1, TRUE);
    button_event(1, FALSE);
    EXPECT(next_but_space() && kind == OF_DOWN);
    EXPECT(next() && kind == OF_UP);
    click(app->fields[OF_WIDTH]);
    type(GDK_KEY_Control_L, 0, 'a');
    type_all("p65");
    settle();
    of_set_field(app, OF_WIDTH, TEXT("700"), 1);
    EXPECT(!strcmp(value(OF_WIDTH), "p65"));
    type(GDK_KEY_Control_L, 0, 'z');
    settle();
    EXPECT(strcmp(value(OF_WIDTH), "p65"));
    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, 'z');
    settle();
    EXPECT(!strcmp(value(OF_WIDTH), "p65") && none());
    type(0, 0, GDK_KEY_Return);
    EXPECT(next_but_space() && kind == OF_FIELD && code == OF_WIDTH && !strcmp(text, "p65"));
    EXPECT(none() && app->focus == canvas && gtk_window_get_focus(GTK_WINDOW(app->window)) == canvas);
    click(app->fields[OF_WIDTH]);
    type_all("1");
    settle();
    point(canvas, 210, 210);
    button_event(1, TRUE);
    button_event(1, FALSE);
    EXPECT(next_but_space() && kind == OF_FIELD && code == OF_WIDTH && strchr(text, '1'));
    EXPECT(next() && kind == OF_DOWN && next() && kind == OF_UP);
    click(app->fields[OF_WIDTH]);
    type_all("9");
    settle();
    type(0, 0, GDK_KEY_Escape);
    settle();
    EXPECT(none() && app->focus == canvas);
    of_set_field(app, OF_WIDTH, TEXT("700"), 0);
    EXPECT(!strcmp(value(OF_WIDTH), "700") && !gtk_widget_get_sensitive(app->fields[OF_WIDTH]));
    of_set_field(app, OF_WIDTH, TEXT("700"), 1);
    click(app->fields[OF_KERN]);
    type_all("-55");
    type(GDK_KEY_Control_L, GDK_KEY_Shift_L, 't');
    EXPECT(next_but_space() && kind == OF_FIELD && code == OF_KERN && !strcmp(text, "-55"));
    EXPECT(next() && kind == OF_COMMAND && code == 16);
    click(app->fields[OF_SAMPLE]);
    type_all("ab");
    EXPECT(next_but_space() && kind == OF_FIELD && code == OF_SAMPLE && !strcmp(text, "a"));
    EXPECT(next() && kind == OF_FIELD && code == OF_SAMPLE && !strcmp(text, "ab"));
    of_set_field(app, OF_SAMPLE, TEXT("other"), 1);
    EXPECT(!strcmp(value(OF_SAMPLE), "ab"));

    /* A menu takes the keyboard for a moment. Its commands still know the field. */
    GtkWidget *edit = gtk_widget_get_next_sibling(gtk_widget_get_first_child(app->bar));
    click(edit);
    type(0, 0, GDK_KEY_Return);
    settle();
    EXPECT(next() && kind == OF_FIELD && code == OF_SAMPLE && strcmp(text, "ab"));
    EXPECT(none() && field_of(app, gtk_window_get_focus(GTK_WINDOW(app->window))) == OF_SAMPLE);
    click(canvas);
    EXPECT(next_but_space() && kind == OF_DOWN && next() && kind == OF_UP);
    click(edit);
    type(0, 0, GDK_KEY_Return);
    EXPECT(next_but_space() && kind == OF_COMMAND && code == 7);
    settle();
    EXPECT(none() && gtk_window_get_focus(GTK_WINDOW(app->window)) == canvas);

    of_axis_count(app, 2);
    of_axis(app, 0, TEXT("Weight"), 100, 400, 900);
    of_axis(app, 1, TEXT("Width"), 75, 100, 125);
    settle();
    GtkWidget *weight = g_array_index(app->sliders, OFAxis, 0).slider;
    EXPECT(none() && gtk_range_get_value(GTK_RANGE(weight)) == 400 && gtk_widget_get_width(weight) >= 40);
    double middle = gtk_widget_get_height(weight) / 2.0, end = gtk_widget_get_width(weight);
    point(weight, end / 2, middle);
    settle();
    button_event(1, TRUE);
    settle();
    point(weight, end * 0.8, middle);
    settle();
    point(weight, end - 1, middle);
    settle();
    button_event(1, FALSE);
    double last = 0;
    int moves = 0;
    while (next_but_space()) { EXPECT(kind == OF_AXIS && code == 0 && x >= last); last = x; ++moves; }
    EXPECT(moves >= 2 && last == 900);
    of_axis_count(app, 0);
    settle();
    EXPECT(app->focus == canvas && gtk_window_get_focus(GTK_WINDOW(app->window)) == canvas);

    step = 0;
    g_timeout_add(30, write_kerning, NULL);
    EXPECT(of_edit_text(app, TEXT("Kerning"), TEXT("One pair on each line."), TEXT("A\tV\t-40\n")) == 1 && !problems);
    EXPECT(of_edited_length(app) == 10 && of_edited(app, (uint8_t *)text, 9) == -1 && of_edited(app, (uint8_t *)text, 10) == 10);
    EXPECT(!memcmp(text, "A\tV\t-40\nab", 10));
    step = 0;
    g_timeout_add(30, leave_text, NULL);
    EXPECT(of_edit_text(app, TEXT("Kerning"), TEXT(""), TEXT("x")) == 0);
    settle();
    EXPECT(none());

    static const struct { guint key; const char *label; int32_t answer; } answers[] = {
        {GDK_KEY_Return, NULL, 0}, {GDK_KEY_Escape, NULL, 1}, {0, "Cancel", 1}, {0, "Don’t Save", 2}, {0, "Save", 0}};
    for (guint i = 0; i < G_N_ELEMENTS(answers); ++i) {
        step = 0;
        if (answers[i].label) g_timeout_add(30, press_button, (gpointer)answers[i].label); else g_timeout_add(30, press_key, GUINT_TO_POINTER(answers[i].key));
        int32_t answer = ask_save();
        if (answer != answers[i].answer) fprintf(stderr, "question %u: %d\n", i, answer);
        EXPECT(answer == answers[i].answer);
        settle();
    }

    gtk_window_close(GTK_WINDOW(app->window));
    EXPECT(next_but_space() && kind == OF_CLOSE && gtk_widget_get_visible(app->window));
    type(GDK_KEY_Control_L, 0, 'q');
    EXPECT(next_but_space() && kind == OF_CLOSE);
    char *inside = whole_font(g_strdup("/tmp/a b.ufo/glyphs/A_.glif")), *outside = whole_font(g_strdup("/tmp/a.ttf"));
    EXPECT(!strcmp(inside, "/tmp/a b.ufo") && !strcmp(outside, "/tmp/a.ttf"));
    g_free(inside);
    g_free(outside);

    of_begin(app);
    for (int i = -1; i < 12; ++i) of_step(app, i, 10, 10, 5, 5, 5, 5, i);
    of_label(app, TEXT("x"));
    of_end(app);
    of_message(app, TEXT("Message"));
    of_title(app, TEXT("a.ufo"), 1);
    settle();
    EXPECT(!strcmp(gtk_window_get_title(GTK_WINDOW(app->window)), "• a.ufo"));
    of_close(app);
    puts("window events passed");
    return 0;
}
