package inc.nexvary.mq.smoke;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.TextView;

public final class MainActivity extends Activity {
    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        TextView label = new TextView(this);
        label.setBackgroundColor(Color.rgb(16, 32, 48));
        label.setTextColor(Color.WHITE);
        label.setTextSize(24);
        label.setGravity(Gravity.CENTER);
        label.setText("NEXVARY MQ\nAndroid smoke fixture");
        setContentView(label);
    }
}
