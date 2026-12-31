// The .raw header holds two 32-bit integers for width and height, followed by premultiplied RGBA pixels.
#import <AppKit/AppKit.h>
#import <PDFKit/PDFKit.h>
#import <WebKit/WebKit.h>

static NSBitmapImageRep *page(NSInteger width, NSInteger height) {
    return [[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL pixelsWide:width pixelsHigh:height bitsPerSample:8
        samplesPerPixel:4 hasAlpha:YES isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:width * 4 bitsPerPixel:32];
}
static BOOL save(NSBitmapImageRep *image, NSString *path) {
    uint32_t size[2] = {(uint32_t)image.pixelsWide, (uint32_t)image.pixelsHigh};
    NSMutableData *data = [NSMutableData dataWithBytes:size length:sizeof size];
    [data appendBytes:image.bitmapData length:image.bytesPerRow * image.pixelsHigh];
    return [data writeToFile:[path stringByAppendingString:@".raw"] atomically:YES];
}
@interface Loader : NSObject <WKNavigationDelegate>
@property BOOL done;
@end
@implementation Loader
- (void)webView:(WKWebView *)view didFinishNavigation:(WKNavigation *)navigation { self.done = YES; }
@end
static void spin(BOOL (^until)(void)) {
    NSDate *limit = [NSDate dateWithTimeIntervalSinceNow:20];
    while (!until() && limit.timeIntervalSinceNow > 0)
        [NSRunLoop.currentRunLoop runMode:NSDefaultRunLoopMode beforeDate:[NSDate dateWithTimeIntervalSinceNow:0.005]];
}

int main(void) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        NSData *input = [NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];
        NSString *list = [[NSString alloc] initWithData:input encoding:NSUTF8StringEncoding];
        for (NSString *path in [list componentsSeparatedByString:@"\n"]) {
            if (!path.length) continue;
            NSString *found = @"";
            if ([path.pathExtension isEqual:@"pdf"]) {
                PDFDocument *document = [[PDFDocument alloc] initWithURL:[NSURL fileURLWithPath:path]];
                if (document.pageCount != 1) { fprintf(stderr, "Could not open %s\n", path.UTF8String); return 1; }
                PDFPage *sheet = [document pageAtIndex:0];
                NSRect box = [sheet boundsForBox:kPDFDisplayBoxMediaBox];
                NSBitmapImageRep *image = page(box.size.width, box.size.height);
                NSGraphicsContext *context = [NSGraphicsContext graphicsContextWithBitmapImageRep:image];
                CGContextDrawPDFPage(context.CGContext, sheet.pageRef);
                [context flushGraphics];
                if (!save(image, path)) return 1;
                found = sheet.string ?: @"";
            } else {
                NSString *source = [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:NULL];
                NSXMLDocument *document = [[NSXMLDocument alloc] initWithXMLString:source options:0 error:NULL];
                if (!document) { fprintf(stderr, "Invalid XML in %s\n", path.UTF8String); return 1; }
                NSRect box = NSMakeRect(0, 0, [document.rootElement attributeForName:@"width"].stringValue.doubleValue,
                    [document.rootElement attributeForName:@"height"].stringValue.doubleValue);
                WKWebView *view = [[WKWebView alloc] initWithFrame:box];
                [view setValue:@NO forKey:@"drawsBackground"];
                Loader *loader = [Loader new];
                view.navigationDelegate = loader;
                [view loadHTMLString:[NSString stringWithFormat:
                    @"<style>body{margin:0;overflow:hidden}svg{display:block}</style>%@", source] baseURL:nil];
                spin(^BOOL { return loader.done; });
                __block NSImage *shot = nil;
                __block BOOL finished = NO;
                WKSnapshotConfiguration *options = [WKSnapshotConfiguration new];
                options.rect = box;
                [view takeSnapshotWithConfiguration:options completionHandler:^(NSImage *image, NSError *error) {
                    shot = image; finished = YES;
                }];
                spin(^BOOL { return finished; });
                if (!shot) { fprintf(stderr, "Could not draw %s\n", path.UTF8String); return 1; }
                NSBitmapImageRep *image = page(box.size.width, box.size.height);
                [NSGraphicsContext saveGraphicsState];
                NSGraphicsContext.currentContext = [NSGraphicsContext graphicsContextWithBitmapImageRep:image];
                [shot drawInRect:box];
                [NSGraphicsContext restoreGraphicsState];
                if (!save(image, path)) return 1;
            }
            NSData *json = [NSJSONSerialization dataWithJSONObject:@[found] options:0 error:NULL];
            printf("%s\n", [[NSString alloc] initWithData:json encoding:NSUTF8StringEncoding].UTF8String);
        }
    }
    return 0;
}
