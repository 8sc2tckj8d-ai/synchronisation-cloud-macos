#import <Cocoa/Cocoa.h>

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
        [NSApp finishLaunching];
        NSString *base = [NSHomeDirectory() stringByAppendingPathComponent:@"Library/Application Support/CloudFolderSync"];
        NSString *config = [base stringByAppendingPathComponent:@"config.json"];
        NSString *script = [NSBundle.mainBundle pathForResource:@"sync" ofType:@"py"];
        NSString *report = [base stringByAppendingPathComponent:@"result.txt"];
        NSString *log = [base stringByAppendingPathComponent:@"execution.log"];
        if (!script || ![[NSFileManager defaultManager] fileExistsAtPath:config]) return 2;
        if (![[NSFileManager defaultManager] fileExistsAtPath:log])
            [[NSFileManager defaultManager] createFileAtPath:log contents:nil attributes:@{NSFilePosixPermissions:@0600}];
        NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:log];
        if (!handle) return 2;
        [handle seekToEndOfFile];
        NSTask *task = [NSTask new];
        task.executableURL = [NSURL fileURLWithPath:@"/usr/bin/python3"];
        NSMutableArray *args = [@[@"-I", @"-B", script, config] mutableCopy];
        if (argc == 2 && !strcmp(argv[1], "--check")) [args addObject:@"--check"];
        task.arguments = args;
        task.standardOutput = handle;
        task.standardError = handle;
        NSError *error = nil;
        int code = 2;
        if ([task launchAndReturnError:&error]) {
            [task waitUntilExit];
            code = task.terminationStatus;
        } else {
            [handle writeData:[error.localizedDescription dataUsingEncoding:NSUTF8StringEncoding]];
        }
        NSString *message = [NSString stringWithFormat:@"%@ code=%d\n", [NSDate date], code];
        [message writeToFile:report atomically:YES encoding:NSUTF8StringEncoding error:nil];
        return code;
    }
}
