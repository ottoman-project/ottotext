/* Run under Xvfb. These tests move the pointer and type into the active display. */
#include <stdio.h>
#include <stdlib.h>

/* The headers of XTest are not always installed, so declare what is used. */
typedef struct _XDisplay Display;
Display *XOpenDisplay(const char *);
int XSync(Display *, int);
unsigned char XKeysymToKeycode(Display *, unsigned long);
int XTestFakeKeyEvent(Display *, unsigned, int, unsigned long);
int XTestFakeButtonEvent(Display *, unsigned, int, unsigned long);
int XTestFakeMotionEvent(Display *, int, int, int, unsigned long);
static Display *server;

static void settle(void) { for (int i = 0; i < 6; ++i) { g_usleep(10000); while (g_main_context_iteration(NULL, FALSE)) {} } }
static void key(guint value, gboolean down) { XTestFakeKeyEvent(server, XKeysymToKeycode(server, value), down, 0); XSync(server, 0); }
static void type(guint held, guint also, guint value) {
    if (held) key(held, TRUE);
    if (also) key(also, TRUE);
    key(value, TRUE);
    key(value, FALSE);
    if (also) key(also, FALSE);
    if (held) key(held, FALSE);
}
static void type_all(const char *letters) { for (; *letters; ++letters) type(0, 0, (guchar)*letters); }
/* The window is at the corner of the display, since nothing manages windows there. */
static void point(GtkWidget *widget, double px, double py) {
    GtkNative *native = gtk_widget_get_native(widget);
    double left = 0, top = 0;
    graphene_point_t to = {0};
    gtk_native_get_surface_transform(native, &left, &top);
    (void)gtk_widget_compute_point(widget, GTK_WIDGET(native), &GRAPHENE_POINT_INIT((float)px, (float)py), &to);
    XTestFakeMotionEvent(server, -1, (int)lround(to.x + left), (int)lround(to.y + top), 0);
    XSync(server, 0);
}
static void button_event(int which, gboolean down) { XTestFakeButtonEvent(server, (unsigned)which, down, 0); XSync(server, 0); }
static void click(GtkWidget *widget) {
    point(widget, gtk_widget_get_width(widget) / 2.0, gtk_widget_get_height(widget) / 2.0);
    settle();
    button_event(1, TRUE);
    button_event(1, FALSE);
    settle();
}
static GtkWidget *part(GtkWidget *in, GType wanted, const char *label) {
    if (g_type_is_a(G_OBJECT_TYPE(in), wanted) && (!label || !g_strcmp0(gtk_button_get_label(GTK_BUTTON(in)), label))) return in;
    for (GtkWidget *child = gtk_widget_get_first_child(in); child; child = gtk_widget_get_next_sibling(child)) {
        GtkWidget *found = part(child, wanted, label);
        if (found) return found;
    }
    return NULL;
}
static GtkWidget *window_beside(GtkWidget *main_window) {
    GListModel *all = gtk_window_get_toplevels();
    for (guint i = 0; i < g_list_model_get_n_items(all); ++i) {
        GtkWidget *window = g_list_model_get_item(all, i);
        g_object_unref(window);
        if (window != main_window && gtk_widget_get_mapped(window)) return window;
    }
    return NULL;
}
static gboolean start_test(void) {
    if (g_strcmp0(g_getenv("OTTO_VIRTUAL_DISPLAY"), "1")) {
        fputs("This moves the pointer and types. Run it on a display of its own:\nOTTO_VIRTUAL_DISPLAY=1 xvfb-run -a -s \"-screen 0 1600x1000x24\" PROGRAM\n", stderr);
        return FALSE;
    }
    /* File dialogs would open on the desktop of the person who is logged in. */
    g_setenv("GDK_BACKEND", "x11", TRUE);
    g_setenv("GDK_DEBUG", "no-portals", TRUE);
    g_setenv("DBUS_SESSION_BUS_ADDRESS", "disabled:", TRUE);
    g_setenv("GTK_A11Y", "none", TRUE);
    /* The dialogs keep their size in the settings of that person. */
    g_setenv("GSETTINGS_BACKEND", "memory", TRUE);
    g_log_set_always_fatal(G_LOG_LEVEL_CRITICAL | G_LOG_LEVEL_ERROR);
    server = XOpenDisplay(NULL);
    if (!server) fputs("No X server was found\n", stderr);
    return server != NULL;
}
