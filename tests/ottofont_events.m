#import <AppKit/AppKit.h>
#include <stdio.h>
#include <string.h>
#include "ottofont.h"

static OFWindow *app;
static NSWindow *window;
static int32_t kind, code, clicks, flags;
static double x, y, dx, dy;
static char text[256];

#define EXPECT(condition) do { if (!(condition)) { fprintf(stderr, "line %d: %s\n", __LINE__, #condition); return 1; } } while (0)
#define TEXT(value) (const uint8_t *)value, (int32_t)strlen(value)

static BOOL next(void) {
    for (int i = 0; i < 20; ++i) {
        if (of_next(app, &kind, &code, &clicks, &flags, &x, &y, &dx, &dy)) {
            int32_t length = of_event_text(app, (uint8_t *)text, sizeof text - 1);
            text[length > 0 ? length : 0] = 0;
            if (kind != OF_RESIZE && kind != OF_HOVER) return YES;
        } else of_wait(app, 0.02);
    }
    return NO;
}
static NSView *find(NSView *view, BOOL (^good)(NSView *)) {
    if (good(view)) return view;
    for (NSView *child in view.subviews) { NSView *found = find(child, good); if (found) return found; }
    return nil;
}
static NSView *named(NSString *name) {
    return find(window.contentView, ^BOOL(NSView *view) { return [view isKindOfClass:NSControl.class] && [view.accessibilityLabel isEqual:name]; });
}
static void mouse(NSEventType type, NSView *view, double px, double py, NSEventModifierFlags modifiers, NSInteger count) {
    NSPoint p = [view convertPoint:NSMakePoint(px, py) toView:nil];
    NSEvent *event = [NSEvent mouseEventWithType:type location:p modifierFlags:modifiers timestamp:NSProcessInfo.processInfo.systemUptime
        windowNumber:window.windowNumber context:nil eventNumber:0 clickCount:count pressure:1];
    /* AppKit gives a hidden window no mouse events, so find the view under the point as it would. */
    NSView *hit = [window.contentView.superview hitTest:p];
    if (type == NSEventTypeLeftMouseDown) [hit mouseDown:event];
    else if (type == NSEventTypeLeftMouseDragged) [hit mouseDragged:event];
    else [hit mouseUp:event];
}
static NSEvent *key(NSEventType type, NSString *characters, NSEventModifierFlags modifiers) {
    return [NSEvent keyEventWithType:type location:NSZeroPoint modifierFlags:modifiers timestamp:NSProcessInfo.processInfo.systemUptime
        windowNumber:window.windowNumber context:nil characters:characters charactersIgnoringModifiers:characters isARepeat:NO keyCode:0];
}
static NSWindow *panel_window(void) {
    for (NSWindow *candidate in NSApp.windows) if ([candidate.title isEqual:@"Kerning"]) return candidate;
    return nil;
}
static NSView *panel_part(Class type, NSString *title) {
    return find(panel_window().contentView, ^BOOL(NSView *view) { return [view isKindOfClass:type] && (!title || [((NSButton *)view).title isEqual:title]); });
}
static void picture(NSView *content, NSString *path) {
    /* The picture has no background of its own, so dark mode would hide the labels. */
    content.window.appearance = [NSAppearance appearanceNamed:NSAppearanceNameAqua];
    [content layoutSubtreeIfNeeded];
    NSBitmapImageRep *image = [content bitmapImageRepForCachingDisplayInRect:content.bounds];
    [content cacheDisplayInRect:content.bounds toBitmapImageRep:image];
    [[image representationUsingType:NSBitmapImageFileTypePNG properties:@{}] writeToFile:path atomically:YES];
}
int main(int argc, char **argv) {
    @autoreleasepool {
        app = of_open(1);
        EXPECT(app);
        NSApp.activationPolicy = NSApplicationActivationPolicyProhibited;
        [NSApp finishLaunching];
        of_menu(app, TEXT("Edit"), TEXT("Undo"), 'z', OF_APPLE, 7);
        of_menu(app, TEXT("Edit"), TEXT("Copy"), 'c', OF_APPLE, 10);
        of_menu(app, TEXT("Edit"), TEXT("Delete"), 8, 0, 13);
        of_menu(app, TEXT("Tools"), TEXT("Pen"), 'p', 0, 24);
        of_tool(app, TEXT("cursorarrow"), TEXT("Select (V)"), 23);
        of_tool(app, TEXT("pencil.tip"), TEXT("Pen (P)"), 24);
        for (NSWindow *candidate in NSApp.windows) if ([candidate.title isEqual:@"OttoFont"]) window = candidate;
        EXPECT(window);
        [window layoutIfNeeded];
        NSView *canvas = find(window.contentView, ^BOOL(NSView *view) { return [view isKindOfClass:NSClassFromString(@"OFCanvas")]; });
        EXPECT(canvas && of_width(app) > 400 && of_height(app) > 400);
        while (next()) {}
        EXPECT(!window.isVisible && !NSApp.active);

        mouse(NSEventTypeLeftMouseDown, canvas, 40, 60, NSEventModifierFlagShift, 2);
        mouse(NSEventTypeLeftMouseDragged, canvas, 50, 70, 0, 1);
        mouse(NSEventTypeLeftMouseDragged, canvas, 60, 90, 0, 1);
        mouse(NSEventTypeLeftMouseUp, canvas, 60, 90, 0, 1);
        EXPECT(next() && kind == OF_DOWN && x == 40 && y == 60 && clicks == 2 && flags == OF_SHIFT);
        EXPECT(next() && kind == OF_DRAG && x == 50 && y == 70);
        EXPECT(next() && kind == OF_DRAG && x == 60 && y == 90);
        EXPECT(next() && kind == OF_UP);
        EXPECT(window.firstResponder == canvas);

        [window sendEvent:key(NSEventTypeKeyDown, @"p", 0)];
        EXPECT(next() && kind == OF_COMMAND && code == 24);
        [window sendEvent:key(NSEventTypeKeyDown, @"\x7f", 0)];
        EXPECT(next() && kind == OF_COMMAND && code == 13);
        unichar left = NSLeftArrowFunctionKey;
        [window sendEvent:key(NSEventTypeKeyDown, [NSString stringWithCharacters:&left length:1], NSEventModifierFlagShift)];
        EXPECT(next() && kind == OF_ARROW && code == 0 && flags == OF_SHIFT);
        [window sendEvent:key(NSEventTypeKeyDown, @" ", 0)];
        [window sendEvent:key(NSEventTypeKeyUp, @" ", 0)];
        EXPECT(next() && kind == OF_SPACE && code == 1);
        EXPECT(next() && kind == OF_SPACE && code == 0);
        [NSApp.mainMenu performKeyEquivalent:key(NSEventTypeKeyDown, @"z", NSEventModifierFlagCommand)];
        EXPECT(next() && kind == OF_COMMAND && code == 7);
        [(NSButton *)named(@"Pen (P)") performClick:nil];
        EXPECT(next() && kind == OF_COMMAND && code == 24);

        NSTextField *width = (NSTextField *)named(@"Width");
        EXPECT(width);
        of_set_field(app, OF_WIDTH, TEXT("600"), 1);
        EXPECT([width.stringValue isEqual:@"600"]);
        [window makeFirstResponder:width];
        [window makeFirstResponder:canvas];
        while (next()) EXPECT(kind == OF_SPACE);
        [window makeFirstResponder:width];
        NSTextView *editor = (NSTextView *)width.currentEditor;
        [editor selectAll:nil];
        [editor insertText:@"p65" replacementRange:editor.selectedRange];
        of_set_field(app, OF_WIDTH, TEXT("700"), 1);
        EXPECT([width.stringValue isEqual:@"p65"]);
        [NSApp.mainMenu performKeyEquivalent:key(NSEventTypeKeyDown, @"c", NSEventModifierFlagCommand)];
        while (next()) EXPECT(kind == OF_SPACE);
        [editor doCommandBySelector:@selector(insertNewline:)];
        EXPECT(next() && kind == OF_FIELD && code == OF_WIDTH && !strcmp(text, "p65"));
        EXPECT(!next() && window.firstResponder == canvas);
        [window makeFirstResponder:width];
        editor = (NSTextView *)width.currentEditor;
        [editor insertText:@"9" replacementRange:editor.selectedRange];
        [editor doCommandBySelector:@selector(cancelOperation:)];
        while (next()) EXPECT(kind == OF_SPACE);
        of_set_field(app, OF_WIDTH, TEXT("700"), 0);
        EXPECT([width.stringValue isEqual:@"700"] && !width.enabled);

        NSTextField *pair = (NSTextField *)named(@"Pair");
        of_set_field(app, OF_KERN, TEXT("-40"), 1);
        EXPECT(pair && [pair.stringValue isEqual:@"-40"] && named(@"As first") && named(@"As second"));
        [window makeFirstResponder:pair];
        [(NSTextView *)pair.currentEditor insertText:@"-55" replacementRange:NSMakeRange(0, 3)];
        [(NSTextView *)pair.currentEditor doCommandBySelector:@selector(insertNewline:)];
        do EXPECT(next()); while (kind == OF_SPACE);
        EXPECT(kind == OF_FIELD && code == OF_KERN && !strcmp(text, "-55"));

        NSTextField *sample = (NSTextField *)named(@"Sample text");
        [window makeFirstResponder:sample];
        [(NSTextView *)sample.currentEditor insertText:@"گل" replacementRange:NSMakeRange(0, 0)];
        do EXPECT(next()); while (kind == OF_SPACE);
        EXPECT(kind == OF_FIELD && code == OF_SAMPLE && !strcmp(text, "گل"));

        of_axis_count(app, 2);
        of_axis(app, 0, TEXT("Weight"), 100, 400, 900);
        of_axis(app, 1, TEXT("Width"), 75, 100, 125);
        [window.contentView layoutSubtreeIfNeeded];
        NSSlider *weight = (NSSlider *)find(window.contentView, ^BOOL(NSView *view) { return [view isKindOfClass:NSSlider.class] && [view.accessibilityLabel isEqual:@"Weight"]; });
        EXPECT(weight && weight.doubleValue == 400 && weight.bounds.size.width >= 40);
        double middle = weight.bounds.size.height / 2, end = weight.bounds.size.width;
        mouse(NSEventTypeLeftMouseDown, weight, end / 2, middle, 0, 1);
        mouse(NSEventTypeLeftMouseDragged, weight, end - 1, middle, 0, 1);
        mouse(NSEventTypeLeftMouseUp, weight, end - 1, middle, 0, 1);
        EXPECT(next() && kind == OF_AXIS && code == 0 && x > 450 && x < 550);
        EXPECT(next() && kind == OF_AXIS && code == 0 && x == 900);
        EXPECT(!next());

        __block int problems = 0, visits = 0;
        NSString *shot = argc == 2 ? [@(argv[1]) stringByAppendingString:@".panel.png"] : nil;
        void (^type)(void) = ^{
            ++visits;
            NSTextView *view = (NSTextView *)panel_part(NSTextView.class, nil);
            NSMenu *edit = [NSApp.mainMenu itemWithTitle:@"Edit"].submenu, *tools = [NSApp.mainMenu itemWithTitle:@"Tools"].submenu;
            id owner = [edit itemWithTitle:@"Undo"].target;
            problems += !view || panel_window().visible || ![view.string isEqual:@"A\tV\t-40\n"];
            problems += ![owner validateMenuItem:[edit itemWithTitle:@"Copy"]] || [owner validateMenuItem:[tools itemWithTitle:@"Pen"]];
            [view insertText:@"ا\tV\t\"5\"" replacementRange:NSMakeRange(view.string.length, 0)];
            NSParagraphStyle *style = [view.textStorage attribute:NSParagraphStyleAttributeName atIndex:view.string.length - 1 effectiveRange:NULL];
            problems += style.baseWritingDirection != NSWritingDirectionLeftToRight;
            if (shot) picture(panel_window().contentView, shot);
            [(NSButton *)panel_part(NSButton.class, @"Apply") performClick:nil];
        };
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC / 20), dispatch_get_main_queue(), type);
        EXPECT(of_edit_text(app, TEXT("Kerning"), TEXT("One pair on each line."), TEXT("A\tV\t-40\n")) == 1);
        EXPECT(visits == 1 && !problems);
        int32_t size = of_edited_length(app);
        EXPECT(size == 16 && of_edited(app, (uint8_t *)text, 15) == -1 && of_edited(app, (uint8_t *)text, 16) == 16);
        EXPECT(!memcmp(text, "A\tV\t-40\nا\tV\t\"5\"", 16));
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC / 20), dispatch_get_main_queue(), ^{ [(NSButton *)panel_part(NSButton.class, @"Cancel") performClick:nil]; });
        EXPECT(of_edit_text(app, TEXT("Kerning"), TEXT(""), TEXT("x")) == 0);
        EXPECT(!next());

        [window performClose:nil];
        EXPECT(next() && kind == OF_CLOSE && [NSApp.windows containsObject:window]);
        [NSApp.delegate applicationShouldTerminate:NSApp];
        EXPECT(next() && kind == OF_CLOSE);
        [NSApp.delegate application:NSApp openURLs:@[[NSURL fileURLWithPath:@"/tmp/a b.ufo"]]];
        EXPECT(next() && kind == OF_FILE && !strcmp(text, "/tmp/a b.ufo"));

        of_begin(app);
        for (int i = -1; i < 12; ++i) of_step(app, i, 10, 10, 5, 5, 5, 5, i);
        of_label(app, TEXT("x"));
        of_end(app);
        [canvas display];
        of_message(app, TEXT("Message"));
        if (argc == 2) {
            picture(window.contentView, @(argv[1]));
        }
        of_close(app);
        puts("window events passed");
    }
    return 0;
}
