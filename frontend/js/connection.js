/**
 * GÖK SENSORLAB - WebSocket Connection Manager
 * Manages WebSocket lifecycle, auto-reconnection with backoff, and telemetry packet dispatch.
 */

class WebSocketClient {
    constructor(url = null, onMessageCallback = null) {
        this.url = url || `ws://${window.location.host}/ws`;
        this.onMessageCallback = onMessageCallback;
        this.ws = null;
        this.isConnected = false;
        this.reconnectTimer = null;
        this.pingTimer = null;
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = 50;
    }

    connect() {
        if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
            return;
        }

        this.updateStatusIndicator("connecting");

        try {
            this.ws = new WebSocket(this.url);

            this.ws.onopen = () => {
                this.isConnected = true;
                this.reconnectAttempts = 0;
                this.updateStatusIndicator("online");
                this.startHeartbeat();
                console.log("[WebSocket] GÖK SENSORLAB telemetry connected.");
            };

            this.ws.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    if (this.onMessageCallback) {
                        this.onMessageCallback(data);
                    }
                } catch (e) {
                    console.debug("[WebSocket] Non-JSON payload:", event.data);
                }
            };

            this.ws.onclose = () => {
                this.isConnected = false;
                this.stopHeartbeat();
                this.updateStatusIndicator("offline");
                this.scheduleReconnect();
            };

            this.ws.onerror = (err) => {
                console.warn("[WebSocket] Error:", err);
                this.ws.close();
            };
        } catch (e) {
            this.scheduleReconnect();
        }
    }

    scheduleReconnect() {
        if (this.reconnectTimer) return;
        const delay = Math.min(5000, 1000 * Math.pow(1.5, this.reconnectAttempts));
        this.reconnectAttempts++;
        this.reconnectTimer = setTimeout(() => {
            this.reconnectTimer = null;
            this.connect();
        }, delay);
    }

    startHeartbeat() {
        this.stopHeartbeat();
        this.pingTimer = setInterval(() => {
            if (this.ws && this.ws.readyState === WebSocket.OPEN) {
                this.ws.send("ping");
            }
        }, 10000);
    }

    stopHeartbeat() {
        if (this.pingTimer) {
            clearInterval(this.pingTimer);
            this.pingTimer = null;
        }
    }

    updateStatusIndicator(state) {
        const led = document.getElementById("ws-status-led");
        const text = document.getElementById("ws-status-text");
        if (!led || !text) return;

        led.className = "led";
        if (state === "online") {
            led.classList.add("ok");
            text.textContent = "Canlı akış";
        } else if (state === "connecting") {
            led.classList.add("warn", "pulse");
            text.textContent = "Bağlanılıyor";
        } else {
            led.classList.add("alarm");
            text.textContent = "Bağlantı koptu";
        }
    }
}

