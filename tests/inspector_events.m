#import <AppKit/AppKit.h>
#include "platform.h"
#import <objc/message.h>
#include <stdio.h>
#include <string.h>

static int failed(const char *reason) { fprintf(stderr, "%s\n", reason); return 1; }

static BOOL has_event(OTWindow *app, int flag) {
    for (int i = 0; i < 12; ++i) if (ot_poll(app) & flag) return YES;
    return NO;
}

// Marked text can generate multiple storage edits in a single AppKit event.
static BOOL editsMatchEditor(OTWindow *app, NSString *before, NSTextView *editor) {
    NSMutableData *source = [[before dataUsingEncoding:NSUTF8StringEncoding] mutableCopy];
    uint8_t bytes[128];
    int32_t start, end, n;
    while ((n = ot_edit(app, &start, &end, bytes, sizeof bytes)) != -1) {
        if (n < 0 || start < 0 || end < start || (NSUInteger)end > source.length) return NO;
        [source replaceBytesInRange:NSMakeRange(start, end-start) withBytes:bytes length:n];
    }
    return [source isEqualToData:[editor.string dataUsingEncoding:NSUTF8StringEncoding]];
}

static NSView *findControl(NSView *view, Class cls, SEL action) {
    if ([view isKindOfClass:cls] && (!action || [(NSControl *)view action] == action)) return view;
    for (NSView *child in view.subviews) {
        NSView *found = findControl(child, cls, action);
        if (found) return found;
    }
    return nil;
}
static NSTextField *findLabel(NSView *view, NSString *text) {
    if ([view isKindOfClass:NSTextField.class] && [[(NSTextField *)view stringValue] isEqual:text])
        return (NSTextField *)view;
    for (NSView *child in view.subviews) {
        NSTextField *found = findLabel(child, text);
        if (found) return found;
    }
    return nil;
}

static NSButton *findButton(NSView *view, NSString *title) {
    if ([view isKindOfClass:NSButton.class] && [((NSButton *)view).title isEqual:title]) return (NSButton *)view;
    for (NSView *child in view.subviews) {
        NSButton *found = findButton(child, title);
        if (found) return found;
    }
    return nil;
}
static NSControl *findNamed(NSView *view, NSString *name) {
    if ([view isKindOfClass:NSControl.class] && [view.accessibilityLabel isEqual:name]) return (NSControl *)view;
    for (NSView *child in view.subviews) {
        NSControl *found = findNamed(child, name);
        if (found) return found;
    }
    return nil;
}
static void set(NSControl *control, double value) { control.doubleValue = value; [control sendAction:control.action to:control.target]; }
static void pick(NSControl *control, NSInteger item) {
    [(NSPopUpButton *)control selectItemAtIndex:item]; [control sendAction:control.action to:control.target];
}

int main(void) {
    @autoreleasepool {
        OTWindow *app = ot_open();
        if (!app) return failed("AppKit window creation failed");
        NSWindow *window = nil;
        for (NSWindow *candidate in NSApp.windows) {
            if ([candidate.title isEqual:@"OttoText 2"]) { window=candidate; break; }
        }
        if (!window) return failed("Inspector window was absent from NSApp.windows");
        NSView *preview = findControl(window.contentView, NSClassFromString(@"OTView"), NULL);
        NSPopUpButton *samples = (NSPopUpButton *)findControl(window.contentView, NSPopUpButton.class, NSSelectorFromString(@"pickSample:"));
        if (!preview || !samples) return failed("Sample menu or preview missing");
        NSSlider *size = (NSSlider *)findControl(window.contentView, NSSlider.class, @selector(change:));
        if (!size || ot_size(app) != 72 || !findLabel(window.contentView, @"72 px")) return failed("Initial font size");
        size.doubleValue = 84.8; [size sendAction:size.action to:size.target];
        if (ot_size(app) != 85 || !findLabel(window.contentView, @"85 px")) return failed("Live font size");
        NSSize original = window.contentView.frame.size;
        [window setContentSize:window.contentMinSize];
        [window layoutIfNeeded];
        NSSize small = preview.frame.size;
        NSRect sliderFrame = [size convertRect:size.bounds toView:window.contentView];
        NSRect paperFrame = [preview convertRect:preview.bounds toView:window.contentView];
        for (NSString *title in @[@"Typography…", @"Characters…", @"Paragraph…", @"Shape…", @"Effects…", @"Export…"]) {
            NSButton *button = findButton(window.contentView, title);
            if (!button || !NSContainsRect(window.contentView.bounds, [button convertRect:button.bounds toView:window.contentView]))
                return failed("Panel buttons at minimum window size");
        }
        if (small.width < 400 || small.height < 200 || NSIntersectsRect(sliderFrame, paperFrame))
            return failed("Preview at minimum window size");
        [window setContentSize:original];
        [window layoutIfNeeded];
        if (ot_width(app) <= small.width || ot_height(app) <= small.height) return failed("Preview resize");
        const char *mixed = "Скопје 北京 عثمانلی";
        ot_add_sample(app, (const uint8_t *)"Mixed scripts", 13, (const uint8_t *)mixed, (int32_t)strlen(mixed));
        ot_set_input(app, (const uint8_t *)mixed, (int32_t)strlen(mixed));
        if (samples.indexOfSelectedItem != 1) return failed("Matching text sample");
        uint8_t bytes[128];
        int n = ot_input(app, bytes, sizeof bytes);
        if (n != strlen(mixed) || memcmp(mixed,bytes,n) || !has_event(app, OT_CHANGED)) return failed("UTF-8 input or change notification");
        // The two identical letters straddle an astral character. The bridge must
        // report the actual selected occurrence, including its pre-edit UTF-8 range.
        const char *repeated = "ب😀تبب";
        ot_set_input(app, (const uint8_t *)repeated, (int32_t)strlen(repeated));
        NSTextView *editor = (NSTextView *)findControl(window.contentView, NSTextView.class, NULL);
        [window makeFirstResponder:editor];
        if (!editor || ![editor.string isEqual:@"ب😀تبب"] || !has_event(app, OT_RESET_TEXT)) return failed("Native text editor");
        [editor insertText:@"پ" replacementRange:NSMakeRange(4, 1)];
        if (!has_event(app, OT_TEXT)) return failed("Editor replacement notification");
        int32_t start, end;
        n = ot_edit(app, &start, &end, bytes, sizeof bytes);
        if (start != 8 || end != 10 || n != 2 || memcmp(bytes, "پ", 2)) {
            fprintf(stderr, "Replaced [%d,%d) with %d bytes\n", start, end, n);
            return failed("UTF-16 replacement mapping");
        }
        [editor insertText:@"" replacementRange:NSMakeRange(1, 2)];
        if (!has_event(app, OT_TEXT) || ot_edit(app, &start, &end, bytes, sizeof bytes) != 0 ||
            start != 2 || end != 6) return failed("Astral deletion mapping");
        NSString *prior = [editor.string copy];
        [editor setMarkedText:@"بَ" selectedRange:NSMakeRange(2, 0) replacementRange:NSMakeRange(1, 0)];
        if (!has_event(app, OT_TEXT) || !editsMatchEditor(app, prior, editor)) return failed("IME composition mapping");
        prior = [editor.string copy];
        [editor insertText:@"بَ" replacementRange:editor.markedRange];
        if (!editsMatchEditor(app, prior, editor)) return failed("IME commit mapping");
        // Use a private pasteboard so the test preserves the user's clipboard.
        NSPasteboard *pasteboard = [NSPasteboard pasteboardWithUniqueName];
        [pasteboard setString:@"😀" forType:NSPasteboardTypeString];
        [editor setSelectedRange:NSMakeRange(0, 1)];
        [editor breakUndoCoalescing];
        if (![editor readSelectionFromPasteboard:pasteboard type:NSPasteboardTypeString])
            return failed("Paste into the text editor");
        [pasteboard releaseGlobally];
        if (!has_event(app, OT_TEXT)) return failed("Paste notification");
        n = ot_edit(app, &start, &end, bytes, sizeof bytes);
        if (start != 0 || end != 2 || n != 4) {
            fprintf(stderr, "Paste replaced [%d,%d) with %d bytes\n", start, end, n);
            return failed("Pasted UTF-8 replacement");
        }
        if (!editor.undoManager.canUndo) return failed("Text editor undo history");
        [editor.undoManager undo];
        if (!has_event(app, OT_TEXT) || ot_edit(app, &start, &end, bytes, sizeof bytes) != 2 ||
            start != 0 || end != 4) return failed("Undo UTF-8 replacement");
        ot_set_input(app, (const uint8_t *)repeated, (int32_t)strlen(repeated));
        if (!has_event(app, OT_RESET_TEXT) || editor.undoManager.canUndo) return failed("New text keeps old undo steps");
        [editor setSelectedRange:NSMakeRange(1, 3)];
        ot_selection(app, &start, &end);
        if (!has_event(app, OT_SELECT) || start != 2 || end != 8) return failed("Selection in the text field");
        ot_set_selection(app, 6, 10);
        if (!NSEqualRanges(editor.selectedRange, NSMakeRange(3, 2)) || has_event(app, OT_SELECT)) return failed("Selection from the preview");
        ot_set_selection(app, 3, 10);
        if (!NSEqualRanges(editor.selectedRange, NSMakeRange(3, 2))) return failed("Selection inside a character");
        [editor insertText:@"a\n\tb" replacementRange:NSMakeRange(0, editor.string.length)];
        if (!has_event(app, OT_TEXT) || ot_edit(app, &start, &end, bytes, sizeof bytes) != 4 || memcmp(bytes, "a\n\tb", 4) || start != 0 || end != 12)
            return failed("Several lines of text");
        if (samples.indexOfSelectedItem != 0) return failed("Custom text indicator after typing lines");
        ot_set_selection(app, 1, 1);
        [preview keyDown:[NSEvent keyEventWithType:NSEventTypeKeyDown location:NSZeroPoint modifierFlags:0 timestamp:0
            windowNumber:window.windowNumber context:nil characters:@"x" charactersIgnoringModifiers:@"x" isARepeat:NO keyCode:7]];
        if (!has_event(app, OT_TEXT) || ot_edit(app, &start, &end, bytes, sizeof bytes) != 1 || start != 1 || end != 1 || bytes[0] != 'x')
            return failed("Typing in the preview");
        int32_t on = 0;
        NSSegmentedControl *styles = (NSSegmentedControl *)findNamed(window.contentView, @"Style");
        NSSegmentedControl *align = (NSSegmentedControl *)findNamed(window.contentView, @"Alignment");
        if (!styles || !align || ot_alignment(app) != 0 || ot_style(app, &on) != 0 || on != 0) return failed("Style and alignment controls");
        [NSApp sendAction:NSSelectorFromString(@"toggleStyle:") to:window.delegate from:[NSApp.mainMenu itemWithTitle:@"Format"].submenu.itemArray[1]];
        ot_set_style(app, OT_BOLD, 0, 0);
        if (!has_event(app, OT_STYLE) || ot_style(app, &on) != OT_ITALIC || on != (OT_BOLD | OT_ITALIC) || ot_style(app, &on) != 0)
            return failed("Style from the menu");
        ot_set_style(app, OT_UNDERLINE, 0, 0);
        if (ot_style(app, &on) != 0 || on != OT_UNDERLINE) return failed("Style at the caret");
        align.selectedSegment = 2; [align sendAction:align.action to:align.target];
        if (!has_event(app, OT_CHANGED) || ot_alignment(app) != 2) return failed("Alignment change");
        int32_t kind = -1;
        if (ot_take_file(app, &kind, bytes, sizeof bytes) != -1) return failed("Fonts before any were added");
        [NSApp sendAction:NSSelectorFromString(@"addFiles:") to:window.delegate from:(id)@[[NSURL fileURLWithPath:@"/tmp/a.ttf"], [NSURL fileURLWithPath:@"/tmp/b.otf"]]];
        NSMenuItem *family = [NSMenuItem new];
        family.title = @"Georgia";
        [NSApp sendAction:NSSelectorFromString(@"addFamily:") to:window.delegate from:family];
        if (!has_event(app, OT_FILES) || ot_take_file(app, &kind, bytes, sizeof bytes) != 10 || kind != 0 || memcmp(bytes, "/tmp/a.ttf", 10) ||
            ot_take_file(app, &kind, bytes, sizeof bytes) != 10 || ot_take_file(app, &kind, bytes, sizeof bytes) != 7 || kind != 1 ||
            memcmp(bytes, "Georgia", 7) || ot_take_file(app, &kind, bytes, sizeof bytes) != -1) return failed("Added fonts");
        ot_scroll_to(app, 90);
        if (!has_event(app, OT_CHANGED) || ot_scroll(app, 200) != 90 || ot_scroll(app, 40) != 40 || ot_scroll(app, -5) != 0) return failed("Scroll limits");
        if (ot_scale(app) < 1) return failed("Screen scale");
        [samples selectItemAtIndex:0];
        ot_set_justify(app, 2);
        if (ot_justify(app) != 2) return failed("Justification control");
        if (samples.indexOfSelectedItem != 0) return failed("Custom text indicator");
        [samples selectItemAtIndex:1]; [samples sendAction:samples.action to:samples.target];
        if (!has_event(app, OT_RESET_TEXT) || ot_input(app, bytes, sizeof bytes) != strlen(mixed) ||
            memcmp(bytes,mixed,strlen(mixed))) return failed("Choosing a text sample");
        ot_summary(app, 2, 14, 1, 0, 1);
        if (!findLabel(window.contentView, @"2 lines   ·   14 glyphs   ·   Metal") ||
            !findLabel(window.contentView, @"1 missing glyph. Try a different sample or load another font."))
            return failed("Preview summary or missing glyph warning");
        NSPoint local = NSMakePoint(30,45);
        NSPoint pos = [preview convertPoint:local toView:nil];
        for (NSUInteger i = 0; i < 2; ++i) {
            NSEvent *event = [NSEvent mouseEventWithType:i ? NSEventTypeLeftMouseDragged : NSEventTypeLeftMouseDown
                location:pos modifierFlags:0 timestamp:0 windowNumber:window.windowNumber context:nil eventNumber:0 clickCount:1 pressure:1];
            if (i) [preview mouseDragged:event]; else [preview mouseDown:event];
            if (!has_event(app, i ? OT_DRAG : OT_CLICK)) return failed("Preview pointer event");
            if (ot_pointer_x(app) != local.x || ot_pointer_y(app) != ot_height(app)-local.y) return failed("Preview coordinate transform");
        }
        NSPopUpButton *mode = (NSPopUpButton *)findControl(window.contentView, NSPopUpButton.class, @selector(change:));
        if (!mode || ot_writing_mode(app) != 0) return failed("Writing mode picker");
        ot_set_writing_mode(app, 1);
        if (mode.indexOfSelectedItem != 1) return failed("Initial writing mode");
        [mode selectItemAtIndex:2]; [mode sendAction:mode.action to:mode.target];
        if (!has_event(app, OT_CHANGED) || ot_writing_mode(app) != 2) return failed("Writing mode change");
        unichar keys[] = {NSLeftArrowFunctionKey, NSRightArrowFunctionKey, NSUpArrowFunctionKey, NSDownArrowFunctionKey};
        int flags[] = {OT_LEFT, OT_RIGHT, OT_UP, OT_DOWN};
        for (NSUInteger i = 0; i < 4; ++i) {
            unichar key = keys[i];
            NSString *characters = [NSString stringWithCharacters:&key length:1];
            NSEvent *event = [NSEvent keyEventWithType:NSEventTypeKeyDown location:pos modifierFlags:0 timestamp:0
                windowNumber:window.windowNumber context:nil characters:characters charactersIgnoringModifiers:characters isARepeat:NO keyCode:0];
            [preview keyDown:event];
            if (!has_event(app,flags[i])) return failed("Preview arrow event");
        }
        NSButton *type = (NSButton *)findControl(window.contentView, NSButton.class, NSSelectorFromString(@"showType:"));
        if (!type) return failed("Typography button missing");
        [type performClick:nil];
        NSWindow *panel = nil;
        for (NSWindow *candidate in NSApp.windows)
            if ([candidate.title isEqual:@"Typography"]) { panel = candidate; break; }
        if (!panel.isVisible) return failed("Typography panel did not open");
        const uint8_t label[] = {0, 'T', 0, 'e', 0, 's', 0, 't'};
        ot_type_face(app, label, sizeof label);
        ot_type_face(app, label, sizeof label);
        ot_type_reset(app);
        ot_context(app, 1, 0x61726162, 1, 8, 2);
        NSPopUpButton *preferred = (NSPopUpButton *)findControl(window.contentView, NSPopUpButton.class, NSSelectorFromString(@"preferFace:"));
        NSButton *apply = (NSButton *)findControl(panel.contentView, NSButton.class, NSSelectorFromString(@"setFeature:"));
        if (!preferred || ot_preferred_face(app) != 0 || !findLabel(window.contentView, @"Fallback font") ||
            ![apply.title isEqual:@"Apply to selection"]) return failed("Fallback font or feature target");
        if (!findLabel(window.contentView, @"Test") || !findLabel(window.contentView, @"Arabic") ||
            !findLabel(window.contentView, @"Top to bottom") || !findLabel(window.contentView, @"2–8"))
            return failed("Selection context in vertical layout");
        [preferred selectItemAtIndex:1]; [preferred sendAction:preferred.action to:preferred.target];
        if (!has_event(app, OT_FACE) || ot_preferred_face(app) != 1 || ot_type_face_index(app) != 1)
            return failed("Preferred font change");
        ot_set_writing_mode(app, 0);
        ot_context(app, 1, 0x61726162, 1, 8, 8);
        if (!findLabel(window.contentView, @"Right to left") || !findLabel(window.contentView, @"8") ||
            findLabel(window.contentView, @"Fallback font") || ![apply.title isEqual:@"Apply to all"])
            return failed("Caret context in horizontal layout");
        NSComboBox *language = (NSComboBox *)findNamed(panel.contentView, @"Language of the text");
        ot_set_language(app, (const uint8_t *)"tr", 2);
        if (![language.stringValue isEqual:@"tr"] || ot_language(app, bytes, sizeof bytes) != -1) return failed("Initial language");
        [language sendAction:language.action to:language.target];
        if (ot_language(app, bytes, sizeof bytes) != -1) return failed("Unchanged language");
        language.stringValue = @"zh-Hant "; [language sendAction:language.action to:language.target];
        if (!has_event(app, OT_CHANGED) || ot_language(app, bytes, sizeof bytes) != 7 || memcmp(bytes, "zh-Hant", 7)) return failed("Language change");
        pick(findNamed(panel.contentView, @"Fit to pixels"), 2);
        if (!has_event(app, OT_CHANGED) || ot_hinting(app) != 2) return failed("Hinting control");
        ot_set_hinting(app, 0);
        CGFloat fixedHeight = panel.frame.size.height;
        ot_type_preset(app, label, sizeof label);
        ot_type_axis(app, 0x77676874, 200, 900, 400);
        if (panel.frame.size.height <= fixedHeight || !findLabel(panel.contentView, @"Weight"))
            return failed("Variable font controls");
        NSPopUpButton *faces = (NSPopUpButton *)findControl(panel.contentView, NSPopUpButton.class, NSSelectorFromString(@"pickFace:"));
        NSPopUpButton *presets = (NSPopUpButton *)findControl(panel.contentView, NSPopUpButton.class, NSSelectorFromString(@"pickPreset:"));
        NSSlider *axis = (NSSlider *)findControl(panel.contentView, NSSlider.class, NSSelectorFromString(@"moveAxis:"));
        NSTextField *feature = (NSTextField *)findControl(panel.contentView, NSTextField.class, NSSelectorFromString(@"setFeature:"));
        if (!faces || !presets || !axis || !feature) return failed("Typography controls missing");
        [faces selectItemAtIndex:0]; [faces sendAction:faces.action to:faces.target];
        if (!has_event(app, OT_FACE) || ot_type_face_index(app) != 0 || ot_preferred_face(app) != 1)
            return failed("Editing font settings changed the preferred font");
        [presets selectItemAtIndex:2]; [presets sendAction:presets.action to:presets.target];
        if (!has_event(app, OT_PRESET) || ot_type_preset_index(app) != 0) return failed("Instance picker");
        axis.doubleValue = 675; [axis sendAction:axis.action to:axis.target];
        if (!has_event(app, OT_AXES) || ot_type_value(app, 0) != 675 ||
            !findLabel(panel.contentView, @"675")) return failed("Axis slider");
        NSPopUpButton *menu = (NSPopUpButton *)findControl(panel.contentView, NSPopUpButton.class, NSSelectorFromString(@"pickFeature:"));
        if (!menu) return failed("Feature picker missing");
        ot_type_feature_list(app, 0x6c61746e, 0, 2);
        ot_type_feature_item(app, 0x726c6967, 1);
        ot_type_feature_item(app, 0x736d6370, 0);
        if (!menu.enabled || menu.numberOfItems != 3 || [menu itemAtIndex:1].enabled)
            return failed("Required and optional features");
        [menu selectItemAtIndex:2]; [menu sendAction:menu.action to:menu.target];
        if (![feature.stringValue isEqual:@"smcp=1"]) return failed("Selected feature expression");
        [feature sendAction:feature.action to:feature.target];
        if (!has_event(app, OT_FEATURE) || ot_type_feature(app, bytes, sizeof bytes) != 6 ||
            memcmp(bytes, "smcp=1", 6)) return failed("Feature input");
        ot_type_feature_list(app, 0x64657632, 0x48494e20, 0);
        if (menu.enabled || menu.numberOfItems != 1 || ![menu.titleOfSelectedItem containsString:@"dev2"])
            return failed("Feature menu refresh");
        NSButton *paragraph = (NSButton *)findControl(window.contentView, NSButton.class, NSSelectorFromString(@"showParagraph:"));
        [paragraph performClick:nil];
        NSWindow *spacing = nil;
        for (NSWindow *candidate in NSApp.windows)
            if ([candidate.title isEqual:@"Paragraph"]) { spacing = candidate; break; }
        if (!spacing.isVisible) return failed("Paragraph panel did not open");
        NSSlider *letters = (NSSlider *)findControl(spacing.contentView, NSSlider.class, NSSelectorFromString(@"moveSpacing:"));
        letters.doubleValue = 3.3; [letters sendAction:letters.action to:letters.target];
        if (!has_event(app, OT_CHANGED) || ot_spacing(app, 0) != 3.5 || !findLabel(spacing.contentView, @"3.5 px"))
            return failed("Letter spacing control");
        NSPopUpButton *limit = (NSPopUpButton *)findControl(spacing.contentView, NSPopUpButton.class, @selector(change:));
        [limit selectItemAtIndex:2]; [limit sendAction:limit.action to:limit.target];
        if (!has_event(app, OT_CHANGED) || ot_max_lines(app) != 2 || ot_palette(app) != 0) return failed("Line limit control");
        NSPopUpButton *marks = nil;
        for (NSView *line in limit.superview.superview.subviews)
            for (NSView *control in line.subviews)
                if ([control isKindOfClass:NSPopUpButton.class] && [((NSPopUpButton *)control).itemTitles containsObject:@"Trim pairs"])
                    marks = (NSPopUpButton *)control;
        [marks selectItemAtIndex:1]; [marks sendAction:marks.action to:marks.target];
        NSButton *autospace = findButton(spacing.contentView, @"Space Chinese and Japanese from other scripts");
        NSButton *ruby = findButton(spacing.contentView, @"Read {text|reading} as ruby");
        if (!autospace || !ruby) return failed("Paragraph checkboxes missing");
        [autospace performClick:nil];
        if (!has_event(app, OT_CHANGED) || ot_punctuation(app) != 1 || !ot_autospace(app)) return failed("Punctuation controls");
        NSPopUpButton *breaks = nil;
        for (NSView *line in limit.superview.superview.subviews)
            for (NSView *control in line.subviews)
                if ([control isKindOfClass:NSPopUpButton.class] && [((NSPopUpButton *)control).itemTitles containsObject:@"Equal lengths"])
                    breaks = (NSPopUpButton *)control;
        [breaks selectItemAtIndex:2]; [breaks sendAction:breaks.action to:breaks.target];
        if (!has_event(app, OT_CHANGED) || ot_line_breaks(app) != 2) return failed("Line break control");
        set(findNamed(spacing.contentView, @"Paragraphs spacing in pixels"), 12); set(findNamed(spacing.contentView, @"First line spacing in pixels"), -30.2);
        if (!findLabel(spacing.contentView, @"Auto")) return failed("Automatic tab stops");
        set(findNamed(spacing.contentView, @"Tab stops spacing in pixels"), 64); pick(findNamed(spacing.contentView, @"Paragraph direction"), 2);
        if (ot_spacing(app, 3) != 12 || ot_spacing(app, 4) != -30 || ot_spacing(app, 5) != 64 || ot_direction(app) != 2)
            return failed("Paragraph spacing, indent, tab and direction controls");
        NSTextField *stops = (NSTextField *)findNamed(spacing.contentView, @"Listed tab stops");
        NSArray *lists = @[@"120, 240.5", @"240 120", @"12px", @"0", @"  40;80 ,"];
        const int counts[] = {2, 0, 0, 0, 2};
        for (NSUInteger i = 0; i < 5; ++i) {
            stops.stringValue = lists[i];
            [(id)window.delegate controlTextDidChange:[NSNotification notificationWithName:NSControlTextDidChangeNotification object:stops]];
            int found = 0;
            while (ot_tab_stop(app, found) >= 0) ++found;
            if (found != counts[i] || !has_event(app, OT_CHANGED)) return failed("Listed tab stops");
        }
        if (ot_tab_stop(app, 1) != 80) return failed("Tab stop value");
        pick(findNamed(spacing.contentView, @"Text over the line limit"), 1);
        if (!ot_clip(app) || ot_hyphenate(app)) return failed("Line limit ending");
        uint8_t name[128];
        int32_t sort = -1;
        void (*queue)(id, SEL, id, int) = (void (*)(id, SEL, id, int))objc_msgSend;
        queue(window.delegate, NSSelectorFromString(@"queueFonts:kind:"), @[@"/tmp/words.tex"], 2);
        if (ot_take_file(app, &sort, name, sizeof name) != 14 || sort != 2) return failed("Pattern file");
        ot_file_result(app, 0, 0);
        NSPopUpButton *hyphens = (NSPopUpButton *)findNamed(spacing.contentView, @"Hyphenation");
        if (!ot_hyphenate(app) || ![hyphens.titleOfSelectedItem isEqual:@"words.tex"] || hyphens.numberOfItems != 3) return failed("Loaded patterns");
        pick(hyphens, 0);
        if (ot_hyphenate(app)) return failed("Hyphenation turned off");
        [ruby performClick:nil];
        if (!has_event(app, OT_CHANGED) || !ot_ruby(app)) return failed("Ruby control");
        CGFloat plainHeight = spacing.frame.size.height;
        ot_palettes(app, 3);
        if (spacing.frame.size.height <= plainHeight) return failed("Palette control");
        NSButton *reset = (NSButton *)findControl(spacing.contentView, NSButton.class, NSSelectorFromString(@"resetParagraph:"));
        [reset performClick:nil];
        if (!has_event(app, OT_CHANGED) || ot_spacing(app, 0) != 0 || ot_max_lines(app) != 0 || ot_line_breaks(app) != 0 || ot_clip(app) || ot_tab_stop(app, 0) >= 0 ||
            ot_punctuation(app) != 0 || ot_autospace(app) || ot_ruby(app) ||
            ot_spacing(app, 3) != 0 || ot_spacing(app, 4) != 0 || ot_spacing(app, 5) != 0 || ot_direction(app) != 0) return failed("Paragraph reset");
        [findButton(window.contentView, @"Effects…") performClick:nil];
        NSWindow *effects = nil;
        for (NSWindow *candidate in NSApp.windows)
            if ([candidate.title isEqual:@"Effects"]) { effects = candidate; break; }
        if (!effects.isVisible) return failed("Effects panel did not open");
        NSView *look = effects.contentView;
        NSColorWell *first = (NSColorWell *)findNamed(look, @"Text color"), *second = (NSColorWell *)findNamed(look, @"Second gradient color");
        if (ot_fill(app) != 0 || ot_box(app) != 0 || ot_effect(app, OT_OUTLINE) != 0 || ot_effect(app, OT_GLOW) != 0 ||
            ot_effect(app, OT_SHADOW) != 0 || first.enabled || second.enabled) return failed("Effects start turned off");
        has_event(app, OT_CHANGED);
        pick(findNamed(look, @"Text fill"), 1);
        if (!has_event(app, OT_CHANGED) || ot_fill(app) != 1 || !first.enabled || second.enabled) return failed("One text color");
        pick(findNamed(look, @"Text fill"), 2);
        first.color = [NSColor colorWithSRGBRed:1 green:0.2 blue:0 alpha:0.6]; [first sendAction:first.action to:first.target];
        set(findNamed(look, @"Angle"), 44.7);
        if (!has_event(app, OT_CHANGED) || ot_fill(app) != 2 || !second.enabled || ot_effect_color(app, OT_FILL_COLOR) != 0xff330099 ||
            ot_effect(app, OT_ANGLE) != 45 || !findLabel(look, @"45°")) return failed("Gradient controls");
        set(findNamed(look, @"Outline"), 2.4); set(findNamed(look, @"Shadow"), 5); set(findNamed(look, @"Softness"), 7);
        set(findNamed(look, @"Glow"), 12); pick(findNamed(look, @"Box"), 2); set(findNamed(look, @"Padding"), 20); set(findNamed(look, @"Corners"), 9);
        if (ot_effect(app, OT_OUTLINE) != 2.5 || ot_effect(app, OT_SHADOW) != 5 || ot_effect(app, OT_SHADOW_BLUR) != 7 ||
            ot_effect(app, OT_GLOW) != 12 || ot_box(app) != 2 || ot_effect(app, OT_PADDING) != 20 || ot_effect(app, OT_RADIUS) != 9)
            return failed("Effect sliders");
        set(findNamed(look, @"Blur"), 3); pick(findNamed(look, @"Text fill"), 3);
        if (ot_effect(app, OT_BLUR) != 3 || ot_fill(app) != 3 || findNamed(look, @"Middle gradient color").hidden) return failed("Blur or third color");
        NSControl *words = findNamed(look, @"Highlighted share of the words in percent"), *way = findNamed(look, @"Highlight style");
        if (way.enabled) return failed("Highlight style without a highlight");
        set(words, 40.2);
        if (!has_event(app, OT_CHANGED) || ot_highlight(app) != 0.4 || !findLabel(look, @"40%") || !way.enabled) return failed("Highlight control");
        pick(way, 1);
        if (ot_highlight_mode(app) != 1 || !findNamed(look, @"Highlight color").enabled) return failed("Highlight style");
        [findButton(look, @"Reset") performClick:nil];
        if (!has_event(app, OT_CHANGED) || ot_fill(app) != 0 || ot_box(app) != 0 || ot_effect(app, OT_GLOW) != 0 ||
            ot_effect(app, OT_ANGLE) != 90 || ot_effect(app, OT_BLUR) != 0 || ot_highlight(app) != 0 ||
            ot_highlight_mode(app) != 0) return failed("Effects reset");
        [findButton(window.contentView, @"Characters…") performClick:nil];
        [findButton(window.contentView, @"Shape…") performClick:nil];
        NSView *letterView = nil, *shapes = nil;
        for (NSWindow *candidate in NSApp.windows) {
            if (candidate.isVisible && [candidate.title isEqual:@"Characters"]) letterView = candidate.contentView;
            if (candidate.isVisible && [candidate.title isEqual:@"Shape"]) shapes = candidate.contentView;
        }
        if (!letterView || !shapes) return failed("Characters and Shape panels");
        ot_set_style(app, 0, 0, 0);
        pick(findNamed(letterView, @"Underline style"), 4);
        if (!has_event(app, OT_STYLE) || ot_style(app, &on) != (OT_LINE_MASK | OT_UNDERLINE) || on != (4 << OT_LINE_SHIFT | OT_UNDERLINE)) return failed("Underline style");
        NSColorWell *lineColor = (NSColorWell *)findNamed(letterView, @"Underline color");
        lineColor.color = [NSColor colorWithSRGBRed:0 green:1 blue:0 alpha:1]; [lineColor sendAction:lineColor.action to:lineColor.target];
        if (!(ot_style(app, &on) & OT_LINE_COLORED) || !(on & OT_LINE_COLORED) || ot_effect_color(app, OT_UNDERLINE_COLOR) != 0x00ff00ff) return failed("Underline color");
        pick(findNamed(letterView, @"Position"), 1); pick(findNamed(letterView, @"Emphasis mark"), 5); [findButton(letterView, @"Open") performClick:nil];
        const int marked = OT_EMPHASIS_MASK | OT_OPEN | OT_EMPHASIS_COLORED;
        if (ot_style(app, &on) != (OT_POSITION_MASK | marked) || (on & (OT_POSITION_MASK | marked)) != (1 << OT_POSITION_SHIFT | 5 << OT_EMPHASIS_SHIFT | OT_OPEN))
            return failed("Position and emphasis");
        const int32_t shown = OT_BOLD | 2 << OT_LINE_SHIFT | 2 << OT_POSITION_SHIFT | 3 << OT_EMPHASIS_SHIFT | OT_OPEN | 3 << OT_DIGITS_SHIFT | OT_COMBINE | OT_LINE_COLORED | OT_EMPHASIS_COLORED;
        ot_set_style(app, shown, 0x112233ff, 0x445566ff);
        if (ot_style(app, &on) != 0 || on != shown || ot_effect_color(app, OT_UNDERLINE_COLOR) != 0x112233ff || ot_effect_color(app, OT_EMPHASIS_COLOR) != 0x445566ff)
            return failed("Character styles at the caret");
        [findButton(letterView, @"Clear Styles") performClick:nil];
        if (ot_style(app, &on) != OT_STYLE_BITS || on != 0) return failed("Clear styles");
        ot_context(app, 0, 0x61726162, 0, 2, 2);
        if (findNamed(letterView, @"Upright digits").enabled) return failed("Upright digits in horizontal text");
        ot_set_writing_mode(app, 1); ot_context(app, 0, 0x61726162, 0, 2, 4);
        if (!findNamed(letterView, @"Upright digits").enabled || !findButton(letterView, @"Fit the selection into one character").enabled) return failed("Upright digits in columns");
        ot_set_writing_mode(app, 0);
        ot_set_input(app, (const uint8_t *)"ab", 2); has_event(app, OT_RESET_TEXT);
        ot_set_selection(app, 1, 1); ot_insert_object(app);
        if (!has_event(app, OT_TEXT) || ot_edit(app, &start, &end, bytes, sizeof bytes) != 3 || start != 1 || end != 1 || memcmp(bytes, "\xef\xbf\xbc", 3))
            return failed("Place of an image");
        if (ot_path(app, bytes, sizeof bytes) != -1) return failed("Straight text");
        for (int i = 1; i < 4; ++i) {
            pick(findNamed(shapes, @"Shape of the line"), i);
            if (ot_path(app, bytes, sizeof bytes) < 10 || bytes[0] != 'M') return failed("Curves");
        }
        pick(findNamed(shapes, @"Shape of the line"), 4);
        ((NSTextField *)findNamed(shapes, @"Custom path")).stringValue = @"M 1 2 L 3 4";
        if (ot_path(app, bytes, sizeof bytes) != 11 || memcmp(bytes, "M 1 2 L 3 4", 11)) return failed("Custom path");
        ot_path_result(app, 1);
        if (findLabel(shapes, @"Enter one outline in SVG path syntax.").hidden) return failed("Path error");
        set(findNamed(shapes, @"Rotation"), 90);
        NSPoint below = [preview convertPoint:NSMakePoint(NSMidX(preview.bounds), NSMidY(preview.bounds) - 40) toView:nil];
        [preview mouseDown:[NSEvent mouseEventWithType:NSEventTypeLeftMouseDown location:below modifierFlags:0 timestamp:0
            windowNumber:window.windowNumber context:nil eventNumber:0 clickCount:1 pressure:1]];
        if (fabs(ot_pointer_x(app) - ot_width(app) / 2 - 40) > 0.01 || fabs(ot_pointer_y(app) - ot_height(app) / 2) > 0.01) return failed("Pointer on turned text");
        [findButton(shapes, @"Reset") performClick:nil];
        if (ot_effect(app, OT_ROTATE) != 0 || ot_path(app, bytes, sizeof bytes) != -1) return failed("Shape reset");
        [NSApp.keyWindow makeFirstResponder:nil];
        int32_t format = -1;
        if (ot_export(app, &format, bytes, sizeof bytes) != -1) return failed("Export without a file");
        for (NSString *name in @[@"/tmp/ü.png", @"/tmp/ü.svg", @"/tmp/ü.PDF"]) {
            // Paths can store accents as separate characters.
            NSURL *url = [NSURL fileURLWithPath:name];
            [NSApp sendAction:NSSelectorFromString(@"exportTo:") to:window.delegate from:url];
            NSData *path = [url.path dataUsingEncoding:NSUTF8StringEncoding];
            if (!has_event(app, OT_EXPORT) || ot_export(app, &format, bytes, sizeof bytes) != (int)path.length ||
                memcmp(bytes, path.bytes, path.length)) return failed("Export file");
            if (format != ([name hasSuffix:@"png"] ? 0 : [name hasSuffix:@"svg"] ? 1 : 2)) return failed("Export format");
        }
        ot_export_result(app, NULL, 0);
        NSString *saved = [NSString stringWithFormat:@"Saved %@.", [NSURL fileURLWithPath:@"/tmp/ü.PDF"].lastPathComponent];
        if (!findLabel(window.contentView, saved)) return failed("Export result");
        for (NSAppearanceName name in @[NSAppearanceNameDarkAqua, NSAppearanceNameAqua]) {
            window.appearance = [NSAppearance appearanceNamed:name];
            uint32_t color = ot_text_color(app);
            if ((color >> 24 > 127) != (name == NSAppearanceNameDarkAqua) || (color & 255) == 0) return failed("Text color");
        }
        if (!has_event(app, OT_CHANGED)) return failed("Appearance change");
        const uint8_t red[] = {255, 0, 0, 255};
        ot_show(app, red, 1, 1);
        NSBitmapImageRep *shot = [preview bitmapImageRepForCachingDisplayInRect:preview.bounds];
        [preview cacheDisplayInRect:preview.bounds toBitmapImageRep:shot];
        NSColor *center = [shot colorAtX:shot.pixelsWide / 2 y:shot.pixelsHigh / 2];
        if (center.redComponent < 0.8 || center.greenComponent > 0.4) return failed("Colored preview");
        ot_rect(app,0,0,1,20,0);
        ot_rect(app,0,0,20,20,1);
        [window displayIfNeeded];
        ot_preview_error(app, (const uint8_t *)"Layout failed", 13);
        if (!findLabel(window.contentView, @"Layout failed") || findLabel(window.contentView, @"Right to left"))
            return failed("Stale layout after error");
        ot_close(app);
        puts("AppKit layout, text, styles, added fonts, scrolling, samples, selection, font fallback, typography, characters, paragraph, shape, effects, export and color controls passed");
        return 0;
    }
}
