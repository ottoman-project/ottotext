#ifndef OTTO_GTK_COMMON_H
#define OTTO_GTK_COMMON_H 1
#include <gtk/gtk.h>
#include <locale.h>
#include <string.h>

static inline gboolean start_gtk(const char *program, const char *title) {
    /* Honor the user's character locale while keeping numeric parsing and formatting locale-independent. */
    gtk_disable_setlocale();
    setlocale(LC_CTYPE, "");
    g_set_prgname(program);
    g_set_application_name(title);
    if (gtk_init_check()) return TRUE;
    g_printerr("%s needs a desktop. No display was found.\n", title);
    return FALSE;
}
static inline void add_style(const char *css) {
    GtkCssProvider *style = gtk_css_provider_new();
    gtk_css_provider_load_from_string(style, css);
    gtk_style_context_add_provider_for_display(gdk_display_get_default(), GTK_STYLE_PROVIDER(style), GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
    g_object_unref(style);
}
static inline gboolean is_dark(GtkWidget *widget) {
    GdkRGBA ink;
    gtk_widget_get_color(widget, &ink);
    return 0.299f * ink.red + 0.587f * ink.green + 0.114f * ink.blue > 0.5f;
}
static inline char *string(const uint8_t *bytes, int32_t length) {
    return length > 0 && bytes && g_utf8_validate((const char *)bytes, length, NULL) ? g_strndup((const char *)bytes, (gsize)length) : g_strdup("");
}
static inline void name_control(GtkWidget *control, const char *name) {
    gtk_accessible_update_property(GTK_ACCESSIBLE(control), GTK_ACCESSIBLE_PROPERTY_LABEL, name, -1);
}

/* Double literal underscores so GTK does not treat them as mnemonic prefixes. */
static inline char *menu_label(const char *text) {
    char **parts = g_strsplit(text, "_", -1), *label = g_strjoinv("__", parts);
    g_strfreev(parts);
    return label;
}
static inline void append_item(GMenu *menu, const char *title, const char *action, GVariant *target, guint key, GdkModifierType held) {
    char *label = menu_label(title);
    GMenuItem *item = g_menu_item_new(label, NULL);
    g_menu_item_set_action_and_target_value(item, action, target);
    if (key) {
        char *shown = gtk_accelerator_name(key, held);
        g_menu_item_set_attribute(item, "accel", "s", shown);
        g_free(shown);
    }
    g_menu_append_item(menu, item);
    g_object_unref(item);
    g_free(label);
}
static inline GtkWidget *menu_of(GtkWidget *item) {
    GtkWidget *child = gtk_widget_get_first_child(item);
    while (child && !GTK_IS_POPOVER(child)) child = gtk_widget_get_next_sibling(child);
    return child;
}
static inline gboolean has_open_menu(GtkWidget *bar) {
    for (GtkWidget *item = gtk_widget_get_first_child(bar); item; item = gtk_widget_get_next_sibling(item)) {
        GtkWidget *menu = menu_of(item);
        if (menu && gtk_widget_get_mapped(menu)) return TRUE;
    }
    return FALSE;
}
/* A closed menu leaves the keyboard with the menu bar, so the window has to give it back. */
static inline void when_menus_close(GtkWidget *bar, GCallback run, gpointer data) {
    for (GtkWidget *item = gtk_widget_get_first_child(bar); item; item = gtk_widget_get_next_sibling(item)) {
        GtkWidget *menu = menu_of(item);
        if (menu) g_signal_connect(menu, "closed", run, data);
    }
}
static inline gboolean is_in_menus(GtkWidget *part, GtkWidget *bar) {
    return part == bar || gtk_widget_is_ancestor(part, bar) || gtk_widget_get_ancestor(part, GTK_TYPE_POPOVER);
}
static inline void focus_again(GtkWidget *part) {
    if (GTK_IS_TEXT(part)) gtk_text_grab_focus_without_selecting(GTK_TEXT(part)); else gtk_widget_grab_focus(part);
}
static inline GtkFileFilter *filter(const char *name, const char *const *endings, const char *type) {
    GtkFileFilter *made = gtk_file_filter_new();
    gtk_file_filter_set_name(made, name);
    for (; endings && *endings; ++endings) gtk_file_filter_add_suffix(made, *endings);
    if (type) gtk_file_filter_add_mime_type(made, type);
    return made;
}
/* Consumes the caller's reference to the filter. */
static inline void use_filter(GtkFileDialog *dialog, GtkFileFilter *usual) {
    GListStore *filters = g_list_store_new(GTK_TYPE_FILE_FILTER);
    GtkFileFilter *all = gtk_file_filter_new();
    gtk_file_filter_set_name(all, "All files");
    gtk_file_filter_add_pattern(all, "*");
    g_list_store_append(filters, usual);
    g_list_store_append(filters, all);
    gtk_file_dialog_set_filters(dialog, G_LIST_MODEL(filters));
    g_object_unref(usual);
    g_object_unref(all);
    g_object_unref(filters);
}
static inline void use_folder(GtkFileDialog *dialog, char **last) {
    if (!*last) {
        /* Desktop launchers can start the program with / as its working directory. */
        *last = g_get_current_dir();
        if (!strcmp(*last, "/")) { g_free(*last); *last = g_strdup(g_get_home_dir()); }
    }
    GFile *folder = g_file_new_for_path(*last);
    gtk_file_dialog_set_initial_folder(dialog, folder);
    g_object_unref(folder);
}
static inline void keep_folder(char **last, const char *path) { g_free(*last); *last = g_path_get_dirname(path); }
static const GdkModifierType held_keys = GDK_CONTROL_MASK | GDK_ALT_MASK | GDK_SHIFT_MASK;
/* Accept the corresponding Latin shortcut on non-Latin keyboard layouts. */
static inline gboolean is_key(GdkEvent *event, guint pressed, GdkModifierType state, guint key, GdkModifierType held) {
    if (gdk_keyval_to_lower(pressed) == key && (state & held_keys) == held) return TRUE;
    GdkKeyMatch match = event ? gdk_key_event_matches(event, key, held) : GDK_KEY_MATCH_NONE;
    return match == GDK_KEY_MATCH_EXACT || (match == GDK_KEY_MATCH_PARTIAL && gdk_keyval_to_unicode(pressed) > 0x7f);
}
#endif
