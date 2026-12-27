package org.telegram.loom.mediasmoke;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.os.Bundle;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.io.File;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import org.telegram.platform.isolated.IsolatedServiceConnection;

public final class Checks extends Instrumentation {
    @Override public void onCreate(Bundle args) { super.onCreate(args); start(); }
    @Override public void onStart() {
        Bundle report = new Bundle();
        Context context = getTargetContext();
        int code = Activity.RESULT_CANCELED;
        try {
            File dir = context.getCacheDir();
            for (String name : new String[]{"avatar.jpg", "avatar.webp", "builtin.tgs"}) {
                try (InputStream in = context.getAssets().open(name)) {
                    Files.copy(in, new File(dir,name).toPath(), StandardCopyOption.REPLACE_EXISTING);
                }
            }
            System.loadLibrary("ProbeBootstrap");
            if (setFixtureDirectory(dir.getAbsolutePath()) != 0) throw new AssertionError("ARM64 setenv failed");
            System.loadLibrary("LoomMediaSmoke");
            IsolatedServiceConnection.install(context);
            FutureTask<Integer> job = new FutureTask<>(Checks::run);
            new Thread(job, "media-probe").start();
            int status = job.get(150, TimeUnit.SECONDS);
            if (status != 0) throw new AssertionError("native media check failed: " + status);
            report.putString(REPORT_KEY_STREAMRESULT, "PASS: isolated JPEG/WebP quadrant pixels and changing built-in TGS frames");
            code = Activity.RESULT_OK;
        } catch (Throwable failure) {
            report.putString(REPORT_KEY_STREAMRESULT, "FAIL: "+failure);
        }
        finish(code, report);
    }
    private static native int setFixtureDirectory(String path);
    private static native int run();
}
