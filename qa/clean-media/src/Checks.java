package org.telegram.loom.mediasmoke;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.os.Bundle;
import android.system.Os;
import java.io.File;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

public final class Checks extends Instrumentation {
    @Override public void onCreate(Bundle args) { super.onCreate(args); start(); }
    @Override public void onStart() {
        Bundle report = new Bundle();
        Context context = getTargetContext();
        int code = Activity.RESULT_CANCELED;
        try {
            File dir = context.getCacheDir();
            for (String name : context.getAssets().list("fixtures")) {
                try (InputStream in = context.getAssets().open("fixtures/"+name)) {
                    Files.copy(in, new File(dir,name).toPath(), StandardCopyOption.REPLACE_EXISTING);
                }
            }
            Os.setenv("LOOM_MEDIA_FIXTURES", dir.getPath(), true);
            System.loadLibrary("LoomMediaProbe");
            // Match the production initialization boundary: load the client, then enter a worker.
            FutureTask<Integer> job = new FutureTask<>(Checks::run);
            new Thread(job,"media-probe").start();
            int status = job.get(150, TimeUnit.SECONDS);
            final String[] stage = {"ok", "missing fixture directory", "image decode or dimensions",
                "avatar quadrant mismatch", "TGS open or animation metadata", "TGS frame mismatch",
                "unchanged frames or close failure", "native context/bootstrap"};
            if (status != 0) throw new AssertionError("native media check: " +
                (status > 0 && status < stage.length ? stage[status] : Integer.toString(status)));
            report.putString(REPORT_KEY_STREAMRESULT, "PASS: clean feature JNI context, isolated Binder and reference pixels");
            code = Activity.RESULT_OK;
        } catch (Throwable failure) {
            report.putString(REPORT_KEY_STREAMRESULT, "FAIL: "+failure);
        }
        finish(code, report);
    }
    private static native int run();
}
