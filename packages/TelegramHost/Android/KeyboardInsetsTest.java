package org.telegram.loom.android;

public final class KeyboardInsetsTest {
    private static void expect(int value, int requested) {
        if (value != requested) throw new AssertionError(value + " != " + requested);
    }

    private static void check(boolean result) {
        if (!result) throw new AssertionError("unexpected animation identity");
    }

    public static void main(String[] args) {
        KeyboardInsets keyboard = new KeyboardInsets();
        Object open = new Object();
        expect(keyboard.apply(24), 24);
        keyboard.prepare(open);
        // This is onApplyWindowInsets (the final size), before onStart and onProgress.
        expect(keyboard.apply(320), 24);
        keyboard.start(open);
        check(!keyboard.finishIfUnstarted(open));
        for (int height : new int[]{24, 60, 160, 290, 320}) expect(keyboard.progress(height), height);
        check(keyboard.finish(open)); expect(keyboard.bottom(), 320);

        Object close = new Object();
        keyboard.prepare(close); expect(keyboard.apply(24), 320);
        keyboard.start(close);
        expect(keyboard.progress(240), 240);
        Object reopen = new Object();
        keyboard.prepare(reopen); expect(keyboard.apply(400), 240);
        keyboard.start(reopen);
        check(!keyboard.isCurrent(close));
        check(!keyboard.finish(close)); expect(keyboard.bottom(), 240);
        expect(keyboard.progress(360), 360);
        check(keyboard.finish(reopen)); expect(keyboard.bottom(), 400);

        // Android R can stop before start without onEnd.
        Object cancelled = new Object();
        keyboard.prepare(cancelled); expect(keyboard.apply(24), 400);
        check(keyboard.finishIfUnstarted(cancelled)); expect(keyboard.bottom(), 24);
        // Apply outside of animation (API 28/29, static nav bars, rotation).
        expect(keyboard.apply(62), 62);
        check(!keyboard.finishIfUnstarted(cancelled));
        System.out.println("IME opening, closing, interrupted and cancelled-before-start insets OK");
    }
}
