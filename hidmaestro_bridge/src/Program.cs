// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (c) 2026 Hyperion 3 PC Bridge Contributors
//
// Clean-room TCP bridge wrapping HIDMaestro.Core (MIT) to present dual
// virtual Switch 1 Joy-Con (L/R) devices (VID 057E / PID 2006 & 2007).

using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using HIDMaestro;

namespace Hyperion3.HmBridge;

internal sealed class BridgeServer : IDisposable
{
    private const float AccelScale = 4096.0f;
    private const float GyroWireToDps = 936.0f / 13371.0f;

    private readonly string _profilesDir;
    private readonly int _port;
    private readonly object _writeLock = new();
    private readonly object _stateLock = new();

    private TcpListener? _listener;
    private StreamWriter? _activeWriter;
    private volatile bool _subscribed;
    private volatile bool _stopping;

    private HMContext? _context;
    private HMController? _leftCtrl;
    private HMController? _rightCtrl;
    private HMAxis _leftX = HMAxis.X;
    private HMAxis _leftY = HMAxis.Y;
    private HMAxis _rightX = HMAxis.Rx;
    private HMAxis _rightY = HMAxis.Ry;
    private HMGamepadState _leftState;
    private HMGamepadState _rightState;

    public BridgeServer(string profilesDir, int port)
    {
        _profilesDir = profilesDir;
        _port = port;
        _leftState = CreateNeutralState(_leftX, _leftY);
        _rightState = CreateNeutralState(_rightX, _rightY);
    }

    private static HMGamepadState CreateNeutralState(HMAxis xAxis, HMAxis yAxis)
    {
        var axes = new Dictionary<HMAxis, float>(2)
        {
            [xAxis] = 0.5f,
            [yAxis] = 0.5f,
        };
        return new HMGamepadState
        {
            Axes = axes,
            Buttons = HMButton.None,
            HatDegrees = null,
            AccelGY = 1.0f,
        };
    }

    public int Run()
    {
        _listener = new TcpListener(IPAddress.Loopback, _port);
        _listener.Start();

        try
        {
            while (!_stopping)
            {
                TcpClient client;
                try
                {
                    client = _listener.AcceptTcpClient();
                }
                catch (SocketException)
                {
                    break;
                }
                catch (ObjectDisposedException)
                {
                    break;
                }

                client.NoDelay = true;
                HandleClient(client);
                if (_stopping)
                {
                    break;
                }
            }
        }
        finally
        {
            Dispose();
        }

        return 0;
    }

    private void HandleClient(TcpClient client)
    {
        using (client)
        using (NetworkStream stream = client.GetStream())
        using (var reader = new StreamReader(stream, new UTF8Encoding(false), false, 65536, leaveOpen: true))
        using (var writer = new StreamWriter(stream, new UTF8Encoding(false), 4096, leaveOpen: true) { AutoFlush = true, NewLine = "\n" })
        {
            lock (_writeLock)
            {
                _activeWriter = writer;
                _subscribed = false;
            }

            try
            {
                while (!_stopping)
                {
                    string? line = reader.ReadLine();
                    if (line == null)
                    {
                        break;
                    }
                    if (line.Length == 0)
                    {
                        continue;
                    }
                    if (!ProcessCommand(line.Trim()))
                    {
                        break;
                    }
                }
            }
            catch (IOException)
            {
            }
            catch (ObjectDisposedException)
            {
            }
            finally
            {
                lock (_writeLock)
                {
                    if (ReferenceEquals(_activeWriter, writer))
                    {
                        _activeWriter = null;
                        _subscribed = false;
                    }
                }
            }
        }
    }

    private bool ProcessCommand(string line)
    {
        string[] parts = line.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 0)
        {
            return true;
        }

        string cmd = parts[0].ToUpperInvariant();
        switch (cmd)
        {
            case "HELLO":
                SendLine("OK HELLO");
                return true;

            case "INIT":
                try
                {
                    EnsureInitialized();
                    SendLine("OK");
                }
                catch (Exception ex)
                {
                    SendLine("ERR " + SanitizeLine(ex.Message));
                }
                return true;

            case "SUB":
                lock (_writeLock)
                {
                    _subscribed = true;
                }
                SendLine("OK SUB");
                return true;

            case "STATE":
                HandleStateCommand(parts);
                return true;

            case "IMU":
                HandleImuCommand(parts);
                return true;

            case "QUIT":
                _stopping = true;
                SendLine("OK QUIT");
                DisposeDevices();
                return false;

            default:
                SendLine("ERR UNKNOWN_CMD");
                return true;
        }
    }

    private void EnsureInitialized()
    {
        lock (_stateLock)
        {
            if (_context != null && _leftCtrl != null && _rightCtrl != null)
            {
                return;
            }

            DisposeDevicesLocked();

            var ctx = new HMContext(HMBackend.Usbip);
            if (!string.IsNullOrWhiteSpace(_profilesDir) && Directory.Exists(_profilesDir))
            {
                ctx.LoadProfilesFromDirectory(_profilesDir);
            }
            if (ctx.GetProfile("joycon-l") == null || ctx.GetProfile("joycon-r") == null)
            {
                ctx.LoadDefaultProfiles();
            }

            HMProfile leftProfile = ctx.GetProfile("joycon-l")
                ?? throw new InvalidOperationException("Profile 'joycon-l' not found.");
            HMProfile rightProfile = ctx.GetProfile("joycon-r")
                ?? throw new InvalidOperationException("Profile 'joycon-r' not found.");

            (_leftX, _leftY) = (HMAxis.X, HMAxis.Y);
            (_rightX, _rightY) = (HMAxis.Rx, HMAxis.Ry);
            if (leftProfile.Sticks.Count > 0 && leftProfile.Sticks[0].XAxis != HMAxis.None && leftProfile.Sticks[0].YAxis != HMAxis.None)
            {
                (_leftX, _leftY) = (leftProfile.Sticks[0].XAxis, leftProfile.Sticks[0].YAxis);
            }
            if (rightProfile.Sticks.Count > 1 && rightProfile.Sticks[1].XAxis != HMAxis.None && rightProfile.Sticks[1].YAxis != HMAxis.None)
            {
                (_rightX, _rightY) = (rightProfile.Sticks[1].XAxis, rightProfile.Sticks[1].YAxis);
            }
            _leftState = CreateNeutralState(_leftX, _leftY);
            _rightState = CreateNeutralState(_rightX, _rightY);

            HMController leftCtrl = ctx.CreateController(leftProfile, "hyperion3-jc-l", HMBackend.Usbip);
            HMController rightCtrl;
            try
            {
                rightCtrl = ctx.CreateController(rightProfile, "hyperion3-jc-r", HMBackend.Usbip);
            }
            catch
            {
                leftCtrl.Dispose();
                ctx.Dispose();
                throw;
            }

            leftCtrl.OutputReceived += (_, pkt) => OnOutputPacket("L", pkt);
            rightCtrl.OutputReceived += (_, pkt) => OnOutputPacket("R", pkt);

            _context = ctx;
            _leftCtrl = leftCtrl;
            _rightCtrl = rightCtrl;
        }
    }

    private static (HMAxis x, HMAxis y) ResolveStickAxes(HMProfile profile, HMAxis fallbackX, HMAxis fallbackY)
    {
        if (profile.Sticks.Count > 0)
        {
            HMAxis x = profile.Sticks[0].XAxis != HMAxis.None ? profile.Sticks[0].XAxis : fallbackX;
            HMAxis y = profile.Sticks[0].YAxis != HMAxis.None ? profile.Sticks[0].YAxis : fallbackY;
            return (x, y);
        }
        return (fallbackX, fallbackY);
    }

    private void HandleStateCommand(string[] parts)
    {
        if (parts.Length < 8)
        {
            return;
        }

        bool isLeft = parts[1].StartsWith("L", StringComparison.OrdinalIgnoreCase);
        if (!uint.TryParse(parts[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out uint btnMask)
            || !int.TryParse(parts[3], NumberStyles.Integer, CultureInfo.InvariantCulture, out int lx)
            || !int.TryParse(parts[4], NumberStyles.Integer, CultureInfo.InvariantCulture, out int ly)
            || !int.TryParse(parts[5], NumberStyles.Integer, CultureInfo.InvariantCulture, out int rx)
            || !int.TryParse(parts[6], NumberStyles.Integer, CultureInfo.InvariantCulture, out int ry)
            || !float.TryParse(parts[7], NumberStyles.Float, CultureInfo.InvariantCulture, out float hatDeg))
        {
            return;
        }

        lock (_stateLock)
        {
            HMController? ctrl = isLeft ? _leftCtrl : _rightCtrl;
            if (ctrl == null)
            {
                return;
            }

            ref HMGamepadState st = ref (isLeft ? ref _leftState : ref _rightState);
            HMAxis xAxis = isLeft ? _leftX : _rightX;
            HMAxis yAxis = isLeft ? _leftY : _rightY;
            int rawX = isLeft ? lx : rx;
            int rawY = isLeft ? ly : ry;

            // joycon-l/r.json declare stick12-pair with invert=true:
            // raw 4095 (UP) -> normalized 0.0 -> wire 3584 -> SDL -32768 (UP).
            st.Axes ??= new Dictionary<HMAxis, float>(2);
            st.Axes[xAxis] = Math.Clamp(rawX / 4095.0f, 0.0f, 1.0f);
            st.Axes[yAxis] = Math.Clamp(1.0f - (rawY / 4095.0f), 0.0f, 1.0f);
            st.Buttons = (HMButton)btnMask;
            st.HatDegrees = hatDeg < 0.0f ? null : hatDeg;

            ctrl.SubmitState(in st);
        }
    }

    private void HandleImuCommand(string[] parts)
    {
        if (parts.Length < 8)
        {
            return;
        }

        bool isLeft = parts[1].StartsWith("L", StringComparison.OrdinalIgnoreCase);
        if (!int.TryParse(parts[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out int ax)
            || !int.TryParse(parts[3], NumberStyles.Integer, CultureInfo.InvariantCulture, out int ay)
            || !int.TryParse(parts[4], NumberStyles.Integer, CultureInfo.InvariantCulture, out int az)
            || !int.TryParse(parts[5], NumberStyles.Integer, CultureInfo.InvariantCulture, out int gx)
            || !int.TryParse(parts[6], NumberStyles.Integer, CultureInfo.InvariantCulture, out int gy)
            || !int.TryParse(parts[7], NumberStyles.Integer, CultureInfo.InvariantCulture, out int gz))
        {
            return;
        }

        lock (_stateLock)
        {
            HMController? ctrl = isLeft ? _leftCtrl : _rightCtrl;
            if (ctrl == null)
            {
                return;
            }

            ref HMGamepadState st = ref (isLeft ? ref _leftState : ref _rightState);
            // Exact inverse of joycon-l.json / joycon-r.json stateBlock IMU field transforms.
            if (isLeft)
            {
                st.AccelGZ = -ax / AccelScale;
                st.AccelGX = -ay / AccelScale;
                st.AccelGY = az / AccelScale;
                st.GyroDpsZ = -gx * GyroWireToDps;
                st.GyroDpsX = -gy * GyroWireToDps;
                st.GyroDpsY = gz * GyroWireToDps;
            }
            else
            {
                st.AccelGZ = ax / AccelScale;
                st.AccelGX = -ay / AccelScale;
                st.AccelGY = -az / AccelScale;
                st.GyroDpsZ = gx * GyroWireToDps;
                st.GyroDpsX = -gy * GyroWireToDps;
                st.GyroDpsY = -gz * GyroWireToDps;
            }

            ctrl.SubmitState(in st);
        }
    }

    private void OnOutputPacket(string side, HMOutputPacket pkt)
    {
        if (!_subscribed)
        {
            return;
        }

        if (pkt.ReportId != 0x01 && pkt.ReportId != 0x10)
        {
            return;
        }

        ReadOnlySpan<byte> span = pkt.Data.Span;
        if (span.Length < 9)
        {
            return;
        }

        string leftHex = Convert.ToHexString(span.Slice(1, 4)).ToLowerInvariant();
        string rightHex = Convert.ToHexString(span.Slice(5, 4)).ToLowerInvariant();
        SendLine($"RUMBLE {side} {leftHex} {rightHex}", requireSub: true);
    }

    private void SendLine(string text, bool requireSub = false)
    {
        lock (_writeLock)
        {
            if (requireSub && !_subscribed)
            {
                return;
            }
            if (_activeWriter == null)
            {
                return;
            }
            try
            {
                _activeWriter.WriteLine(text);
            }
            catch (IOException)
            {
                _activeWriter = null;
                _subscribed = false;
            }
            catch (ObjectDisposedException)
            {
                _activeWriter = null;
                _subscribed = false;
            }
        }
    }

    private static string SanitizeLine(string message) =>
        message.Replace('\r', ' ').Replace('\n', ' ').Trim();

    private void DisposeDevices()
    {
        lock (_stateLock)
        {
            DisposeDevicesLocked();
        }
    }

    private void DisposeDevicesLocked()
    {
        try { _leftCtrl?.Dispose(); } catch { }
        try { _rightCtrl?.Dispose(); } catch { }
        try { _context?.Dispose(); } catch { }
        _leftCtrl = null;
        _rightCtrl = null;
        _context = null;
    }

    public void Dispose()
    {
        _stopping = true;
        try { _listener?.Stop(); } catch { }
        DisposeDevices();
    }
}

internal static class Program
{
    private static int Main(string[] args)
    {
        string defaultProfiles = Path.GetFullPath(
            Path.Combine(AppContext.BaseDirectory, "..", "..", "hidmaestro_profiles"));
        string profilesDir = args.Length >= 1 && !string.IsNullOrWhiteSpace(args[0])
            ? Path.GetFullPath(args[0])
            : defaultProfiles;

        int port = 3250;
        if (args.Length >= 2 && int.TryParse(args[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out int parsed))
        {
            port = Math.Clamp(parsed, 1024, 65535);
        }

        using var server = new BridgeServer(profilesDir, port);
        Console.CancelKeyPress += (_, e) =>
        {
            e.Cancel = true;
            server.Dispose();
        };
        AppDomain.CurrentDomain.ProcessExit += (_, _) => server.Dispose();

        return server.Run();
    }
}
