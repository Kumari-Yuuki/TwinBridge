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
                    if (!ProcessCommand(line))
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

    private static bool TryNextToken(ref ReadOnlySpan<char> remaining, out ReadOnlySpan<char> token)
    {
        int i = 0;
        while (i < remaining.Length && char.IsWhiteSpace(remaining[i]))
        {
            i++;
        }
        if (i >= remaining.Length)
        {
            remaining = ReadOnlySpan<char>.Empty;
            token = ReadOnlySpan<char>.Empty;
            return false;
        }
        int start = i;
        while (i < remaining.Length && !char.IsWhiteSpace(remaining[i]))
        {
            i++;
        }
        token = remaining.Slice(start, i - start);
        remaining = remaining.Slice(i);
        return true;
    }

    private bool ProcessCommand(string line)
    {
        ReadOnlySpan<char> rest = line.AsSpan();
        if (!TryNextToken(ref rest, out ReadOnlySpan<char> cmd))
        {
            return true;
        }

        if (cmd.Equals("FRAME", StringComparison.OrdinalIgnoreCase))
        {
            HandleFrameCommand(rest);
            return true;
        }
        if (cmd.Equals("STATE", StringComparison.OrdinalIgnoreCase))
        {
            HandleStateCommand(rest);
            return true;
        }
        if (cmd.Equals("IMU", StringComparison.OrdinalIgnoreCase))
        {
            HandleImuCommand(rest);
            return true;
        }
        if (cmd.Equals("HELLO", StringComparison.OrdinalIgnoreCase))
        {
            SendLine("OK HELLO");
            return true;
        }
        if (cmd.Equals("INIT", StringComparison.OrdinalIgnoreCase))
        {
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
        }
        if (cmd.Equals("SUB", StringComparison.OrdinalIgnoreCase))
        {
            lock (_writeLock)
            {
                _subscribed = true;
            }
            SendLine("OK SUB");
            return true;
        }
        if (cmd.Equals("QUIT", StringComparison.OrdinalIgnoreCase))
        {
            _stopping = true;
            SendLine("OK QUIT");
            DisposeDevices();
            return false;
        }

        SendLine("ERR UNKNOWN_CMD");
        return true;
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

            (_leftX, _leftY) = ResolveStickAxes(leftProfile, HMAxis.X, HMAxis.Y);
            (_rightX, _rightY) = ResolveStickAxes(rightProfile, HMAxis.Rx, HMAxis.Ry);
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

    private static void ApplyStateLocked(
        ref HMGamepadState st,
        HMAxis xAxis,
        HMAxis yAxis,
        uint btnMask,
        int rawX,
        int rawY,
        float hatDeg)
    {
        // joycon-l/r.json declare stick12-pair with invert=true:
        // raw 4095 (UP) -> normalized 0.0 -> wire 3584 -> SDL -32768 (UP).
        st.Axes ??= new Dictionary<HMAxis, float>(2);
        st.Axes[xAxis] = Math.Clamp(rawX / 4095.0f, 0.0f, 1.0f);
        st.Axes[yAxis] = Math.Clamp(1.0f - (rawY / 4095.0f), 0.0f, 1.0f);
        st.Buttons = (HMButton)btnMask;
        st.HatDegrees = hatDeg < 0.0f ? null : hatDeg;
    }

    private static void ApplyImuLocked(
        ref HMGamepadState st,
        bool isLeft,
        int ax,
        int ay,
        int az,
        int gx,
        int gy,
        int gz)
    {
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
    }

    private void HandleFrameCommand(ReadOnlySpan<char> rest)
    {
        if (!TryNextToken(ref rest, out ReadOnlySpan<char> sideTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> btnTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> rawXTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> rawYTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> hatTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> axTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> ayTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> azTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> gxTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> gyTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> gzTok))
        {
            return;
        }

        bool isLeft = sideTok[0] == 'L' || sideTok[0] == 'l';
        if (!uint.TryParse(btnTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out uint btnMask)
            || !int.TryParse(rawXTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int rawX)
            || !int.TryParse(rawYTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int rawY)
            || !float.TryParse(hatTok, NumberStyles.Float, CultureInfo.InvariantCulture, out float hatDeg)
            || !int.TryParse(axTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int ax)
            || !int.TryParse(ayTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int ay)
            || !int.TryParse(azTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int az)
            || !int.TryParse(gxTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int gx)
            || !int.TryParse(gyTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int gy)
            || !int.TryParse(gzTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int gz))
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
            ApplyStateLocked(ref st, isLeft ? _leftX : _rightX, isLeft ? _leftY : _rightY, btnMask, rawX, rawY, hatDeg);
            ApplyImuLocked(ref st, isLeft, ax, ay, az, gx, gy, gz);
            ctrl.SubmitState(in st);
        }
    }

    private void HandleStateCommand(ReadOnlySpan<char> rest)
    {
        if (!TryNextToken(ref rest, out ReadOnlySpan<char> sideTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> btnTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> lxTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> lyTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> rxTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> ryTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> hatTok))
        {
            return;
        }

        bool isLeft = sideTok[0] == 'L' || sideTok[0] == 'l';
        if (!uint.TryParse(btnTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out uint btnMask)
            || !int.TryParse(lxTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int lx)
            || !int.TryParse(lyTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int ly)
            || !int.TryParse(rxTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int rx)
            || !int.TryParse(ryTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int ry)
            || !float.TryParse(hatTok, NumberStyles.Float, CultureInfo.InvariantCulture, out float hatDeg))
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
            ApplyStateLocked(
                ref st,
                isLeft ? _leftX : _rightX,
                isLeft ? _leftY : _rightY,
                btnMask,
                isLeft ? lx : rx,
                isLeft ? ly : ry,
                hatDeg);
            ctrl.SubmitState(in st);
        }
    }

    private void HandleImuCommand(ReadOnlySpan<char> rest)
    {
        if (!TryNextToken(ref rest, out ReadOnlySpan<char> sideTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> axTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> ayTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> azTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> gxTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> gyTok)
            || !TryNextToken(ref rest, out ReadOnlySpan<char> gzTok))
        {
            return;
        }

        bool isLeft = sideTok[0] == 'L' || sideTok[0] == 'l';
        if (!int.TryParse(axTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int ax)
            || !int.TryParse(ayTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int ay)
            || !int.TryParse(azTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int az)
            || !int.TryParse(gxTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int gx)
            || !int.TryParse(gyTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int gy)
            || !int.TryParse(gzTok, NumberStyles.Integer, CultureInfo.InvariantCulture, out int gz))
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
            ApplyImuLocked(ref st, isLeft, ax, ay, az, gx, gy, gz);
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
