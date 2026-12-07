package inc.nexvary.mq.smoke;

import android.app.Activity;
import android.content.Context;
import android.os.Bundle;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

public final class MainActivity extends Activity {
    private LinearLayout content;

    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        showForm();
    }

    private void newScreen() {
        content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(24, 24, 24, 24);
        content.setFocusableInTouchMode(true);
        setContentView(content);
    }

    private void label(String description, String text) {
        TextView view = new TextView(this);
        view.setContentDescription(description);
        view.setText(text);
        view.setTextSize(22);
        content.addView(view);
    }

    private void button(String description, String text, View.OnClickListener listener) {
        Button view = new Button(this);
        view.setContentDescription(description);
        view.setText(text);
        view.setOnClickListener(listener);
        content.addView(view);
    }

    private void showForm() {
        newScreen();
        label("fixture-title", "NEXVARY MQ Android fixture");
        EditText name = new EditText(this);
        name.setSingleLine(true);
        name.setHint("Test name");
        name.setContentDescription("test-name");
        content.addView(name);
        button("open-review", "Review", view -> {
            InputMethodManager keyboard = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
            keyboard.hideSoftInputFromWindow(name.getWindowToken(), 0);
            showReview(name.getText().toString());
        });
    }

    private void showReview(String name) {
        newScreen();
        label("review-name", name);
        button("save-once", "Save one item", view -> {
            newScreen();
            // Intentional fixture defect: one save is counted twice.
            label("saved-count", "2");
            button("return-form", "Return to form", back -> showForm());
        });
    }
}
