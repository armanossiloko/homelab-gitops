// Sets up Uptime Kuma through its own socket API (it has no REST API for
// this): login, ntfy notification, monitors. Run by post-up inside the
// container. Monitors are matched by name and only created when missing, so
// changes made in the web UI stay. To silence one, pause it: a deleted or
// renamed monitor is created again on the next deploy.
const { io } = require("socket.io-client");
const env = process.env;
const USER = "modulab";

const socket = io("http://localhost:10009", { reconnection: false, timeout: 15000 });
const fail = (msg) => { console.error(`uptime-kuma: ${msg}`); process.exit(1); };
setTimeout(() => fail("setup timed out; re-run ./homelab up uptime-kuma"), 60000);
socket.on("connect_error", (e) => fail(`not reachable: ${e.message}`));

const once = (event) => new Promise((resolve) => socket.once(event, resolve));
const call = (event, ...args) => new Promise((resolve) => socket.emit(event, ...args, resolve));
const must = async (event, ...args) => {
    const res = await call(event, ...args);
    if (!res.ok) fail(`${event}: ${res.msg}`);
    return res;
};

const http = (name, url, extra = {}) => ({ name, type: "http", url, ...extra });
const monitors = [
    http("Internet", "https://1.1.1.1/cdn-cgi/trace", { interval: 30, retryInterval: 30 }),
    { name: "Router", type: "port", hostname: env.ROUTER_HOST, port: 53, interval: 30, retryInterval: 30 },
    http("Public access", `https://immich.${env.HOMELAB_DOMAIN}/api/server/ping`, {
        description: "Immich through the Cloudflare Tunnel", maxretries: 4,
    }),
    http("Dashboard", "http://localhost:10004/"),
    http("FUTO Notes", "http://localhost:10003/health"),
    http("Immich", "http://localhost:10002/api/server/ping"),
    http("Jellyfin", "http://localhost:10001/health"),
    http("Kaneo", "http://localhost:10010/api/health"),
    http("n8n", "http://localhost:10006/healthz/readiness"),
    http("OpenCloud", "http://localhost:10007/status.php"),
    http("Portainer", "https://localhost:10000/api/system/status", { ignoreTls: true }),
];
// Fed by `./homelab backup`, which reports failures itself. No report for 26
// hours means the nightly backup didn't run.
monitors.push({ name: "Nightly backup", type: "push", pushToken: env.BACKUP_PUSH_TOKEN, interval: 93600, maxretries: 0 });
// Fed by pc-watch/pc_watch.py every 20 s. No report for 2 minutes means the
// watcher itself stopped.
if (env.PC_WATCH_HOST) {
    monitors.push({ name: "PC", type: "push", pushToken: env.PC_PUSH_TOKEN, interval: 120, maxretries: 0 });
    if (env.PC_WATCH_T3_PORT) {
        monitors.push({ name: "T3 Code on PC", type: "push", pushToken: env.T3_PUSH_TOKEN, interval: 120, maxretries: 0 });
    }
}
const defaults = {
    description: null, parent: null, method: "GET", interval: 60, retryInterval: 60, maxretries: 2,
    resendInterval: 0, timeout: 15, maxredirects: 10, accepted_statuscodes: ["200-299"],
    ignoreTls: false, upsideDown: false, expiryNotification: false, domainExpiryNotification: false,
    kafkaProducerBrokers: [], kafkaProducerSaslOptions: { mechanism: "None" }, conditions: [], rabbitmqNodes: [],
};
const notification = {
    name: "ntfy", type: "ntfy", isDefault: true, applyExisting: false,
    ntfyserverurl: "http://localhost:10008", ntfytopic: "alerts",
    ntfyAuthenticationMethod: "usernamePassword",
    ntfyusername: "homelab", ntfypassword: env.NTFY_PUBLISHER_PASSWORD,
    ntfyPriority: 3, ntfyPriorityDown: 4,
};

socket.on("connect", async () => {
    if (await call("needSetup")) {
        await must("setup", USER, env.UPTIME_KUMA_PASSWORD);
        console.log(`created Uptime Kuma login ${USER}`);
    }
    const lists = Promise.all([once("monitorList"), once("notificationList")]);
    const login = await call("login", { username: USER, password: env.UPTIME_KUMA_PASSWORD, token: "" });
    if (!login.ok) {
        console.error("uptime-kuma: password was changed in the web UI, so monitors were not checked");
        process.exit(0);
    }
    const [existing, notifications] = await lists;
    const found = notifications.find((n) => n.name === notification.name);
    const id = found ? found.id : (await must("addNotification", notification, null)).id;

    const names = new Set(Object.values(existing).map((m) => m.name));
    for (const m of monitors.filter((m) => !names.has(m.name))) {
        await must("add", { ...defaults, ...m, notificationIDList: { [id]: true } });
        console.log(`added monitor ${m.name}`);
    }
    process.exit(0);
});
