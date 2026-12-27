package org.telegram.loom.android;

import android.app.Application;
import org.telegram.platform.isolated.IsolatedServiceConnection;

/** Called on the existing native application thread, after the client DSO has been loaded. */
public final class TelegramApplication extends Application {
    public void installMediaServices() {
        // Register the already-loaded DSO with this class loader for native method lookup.
        System.loadLibrary("Telegram");
        IsolatedServiceConnection.install(this);
    }
}
