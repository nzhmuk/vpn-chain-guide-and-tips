# Protection against MAX

**English** | [Русский](max-protection.ru.md) · [← Back to README](../README.md)

MAX is a Russian messenger that may report VPN use. In this setup MAX is excluded from the VPN on the phone ([Setup, Step 9](setup.md#step-9-set-up-the-phones)), so it never sees either server. The same applies to any other app you don't trust.

## What MAX can and can't see

| What MAX may do | Protected? |
| --- | --- |
| See that a VPN is on (Android shows this to every app) | No, this can't be hidden |
| Check its IP through several services to spot split routing | Yes, as long as MAX is excluded from the VPN |
| Use an open local proxy of the VPN app (`127.0.0.1`) to send traffic through your tunnel | Check it (below) |

## Checks after setup and after every Amnezia update

On one phone:

1. **MAX is still in the "without VPN" list** in Amnezia's split tunneling by apps. Updates can reset settings.
2. **No open local proxy.** With the VPN on, install Termux and run:

   ```bash
   pkg install nmap
   nmap -p- 127.0.0.1
   ```

   **See:** no open ports. If 10808 or 10809 is open, turn off Amnezia's **Local Proxy** feature and scan again.

## If something leaks

The most MAX can learn is the RU server's IP. The exit server is never visible to the phone. [Replace the RU server](maintenance.md#replace-a-blocked-ru-server); the exit server and users stay.

The only fully safe option is a separate phone for MAX with no VPN app on it.
