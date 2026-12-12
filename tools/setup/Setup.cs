

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using Microsoft.Win32;

static class Program
{
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool AttachConsole(int processId);

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length > 0 && args[0].StartsWith("/"))
        {
            AttachConsole(-1);
            return Cli.Run(args);
        }

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        MainForm form = new MainForm();
        if (args.Length > 0) form.StartPath = args[0];
        Application.Run(form);
        return 0;
    }
}

static class Payload
{
    public const string KernelFile = "kernel_gfx803.fatbin.zst";
    public const string MetaFile = "kernel_gfx803.meta.json";
    public const string ShimFile = "amdhip64_6.dll";
    public const string AppTitle = "CyclesRX 1.0";

    static byte[] Read(string resource)
    {
        Assembly asm = Assembly.GetExecutingAssembly();
        using (Stream s = asm.GetManifestResourceStream(resource))
        {
            if (s == null)
            {
                throw new InvalidOperationException("missing embedded resource " + resource);
            }
            using (MemoryStream ms = new MemoryStream())
            {
                s.CopyTo(ms);
                return ms.ToArray();
            }
        }
    }

    public static byte[] Kernel { get { return Read("payload_kernel"); } }
    public static byte[] Shim { get { return Read("payload_shim"); } }
    public static string MetaText
    {
        get
        {
            byte[] b = Read("payload_meta");
            return Encoding.UTF8.GetString(b).TrimStart('\uFEFF');
        }
    }

    
    public static string MetaField(string name)
    {
        Match m = Regex.Match(MetaText, "\"" + name + "\"\\s*:\\s*\"([^\"]*)\"");
        return m.Success ? m.Groups[1].Value : null;
    }
}

class BlenderInstall
{
    public string Root;      
    public string Exe;       
    public string Version;   
    public string VersionDir;
    public string Lib;       

    public bool IsComplete { get { return Exe != null && Lib != null; } }
    public string Display { get { return Root + "  (Blender " + (Version ?? "?") + ")"; } }
}

static class Locator
{
    static IEnumerable<string> Roots()
    {
        List<string> roots = new List<string>();
        string pf = Environment.GetEnvironmentVariable("ProgramFiles");
        string pf86 = Environment.GetEnvironmentVariable("ProgramFiles(x86)");
        string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");

        if (pf != null)
        {
            string bf = Path.Combine(pf, "Blender Foundation");
            if (Directory.Exists(bf)) roots.AddRange(SafeDirs(bf));
            roots.Add(pf);
        }
        if (pf86 != null)
        {
            string bf = Path.Combine(pf86, "Blender Foundation");
            if (Directory.Exists(bf)) roots.AddRange(SafeDirs(bf));
        }
        if (local != null)
        {
            string prog = Path.Combine(local, "Programs");
            if (Directory.Exists(prog)) roots.AddRange(SafeDirs(prog));
        }
        foreach (string steam in SteamLibraries())
        {
            roots.Add(Path.Combine(steam, "steamapps", "common", "Blender"));
        }
        roots.Add(Path.Combine(Environment.CurrentDirectory, "blender-test"));
        return roots;
    }

    static IEnumerable<string> SafeDirs(string path)
    {
        try { return Directory.GetDirectories(path); }
        catch { return new string[0]; }
    }

    static IEnumerable<string> SteamLibraries()
    {
        List<string> libs = new List<string>();
        string steam = null;
        try
        {
            using (RegistryKey k = Registry.CurrentUser.OpenSubKey(@"Software\Valve\Steam"))
            {
                if (k != null) steam = k.GetValue("SteamPath") as string;
            }
        }
        catch { }
        if (steam == null) return libs;
        libs.Add(steam.Replace('/', '\\'));
        string vdf = Path.Combine(steam, "steamapps", "libraryfolders.vdf");
        if (!File.Exists(vdf)) return libs;
        try
        {
            foreach (Match m in Regex.Matches(File.ReadAllText(vdf), "\"path\"\\s+\"([^\"]+)\""))
            {
                string p = m.Groups[1].Value.Replace("\\\\", "\\").Replace('/', '\\');
                if (Directory.Exists(p) && !libs.Contains(p)) libs.Add(p);
            }
        }
        catch { }
        return libs;
    }

    public static BlenderInstall Probe(string path)
    {
        if (string.IsNullOrEmpty(path)) return null;
        string root = path.TrimEnd('\\');
        if (File.Exists(root) && root.ToLower().EndsWith("blender.exe"))
        {
            root = Path.GetDirectoryName(root);
        }
        if (!Directory.Exists(root)) return null;

        BlenderInstall b = new BlenderInstall();
        b.Root = root;
        b.Exe = Path.Combine(root, "blender.exe");
        if (!File.Exists(b.Exe)) return null;

        b.Version = FileVersion(b.Exe);
        foreach (string dir in SafeDirs(root))
        {
            string lib = Path.Combine(dir, "scripts\\addons_core\\cycles\\lib");
            if (Directory.Exists(lib))
            {
                b.VersionDir = dir;
                b.Lib = lib;
                if (b.Version == null) b.Version = Path.GetFileName(dir);
                break;
            }
        }
        return b;
    }

    public static string FileVersion(string exe)
    {
        try
        {
            FileVersionInfo vi = FileVersionInfo.GetVersionInfo(exe);
            if (!string.IsNullOrEmpty(vi.FileVersion)) return vi.FileVersion.Trim();
        }
        catch { }
        return null;
    }

    public static List<BlenderInstall> FindAll()
    {
        List<BlenderInstall> found = new List<BlenderInstall>();
        foreach (string root in Roots())
        {
            BlenderInstall b = Probe(root);
            if (b == null && Directory.Exists(root))
            {
                foreach (string sub in SafeDirs(root))
                {
                    BlenderInstall s = Probe(sub);
                    if (s != null && s.IsComplete) AddUnique(found, s);
                }
                continue;
            }
            if (b != null && b.IsComplete) AddUnique(found, b);
        }
        return found;
    }

    static void AddUnique(List<BlenderInstall> list, BlenderInstall b)
    {
        foreach (BlenderInstall x in list)
        {
            if (string.Equals(x.Root, b.Root, StringComparison.OrdinalIgnoreCase)) return;
        }
        list.Add(b);
    }
}

static class Patcher
{
    static readonly byte[] Sig = Hex(
        "56 48 83 EC 30 48 8B 05 ?? ?? ?? ?? 48 31 E0 48 89 44 24 28 " +
        "80 B9 18 01 00 00 00 75 18");
    static readonly bool[] Mask = BuildMask(
        "56 48 83 EC 30 48 8B 05 ?? ?? ?? ?? 48 31 E0 48 89 44 24 28 " +
        "80 B9 18 01 00 00 00 75 18");
    static readonly byte[] PatchBytes = Hex("83 3A 01 75 03 B0 01 C3 31 C0 C3");

    static string[] Tokens(string s)
    {
        return s.Trim().Split(new char[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
    }

    static byte[] Hex(string s)
    {
        string[] t = Tokens(s);
        List<byte> b = new List<byte>();
        foreach (string x in t)
        {
            if (x == "??") { b.Add(0); continue; }
            b.Add(Convert.ToByte(x, 16));
        }
        return b.ToArray();
    }

    static bool[] BuildMask(string s)
    {
        string[] t = Tokens(s);
        bool[] m = new bool[t.Length];
        for (int i = 0; i < t.Length; i++) m[i] = t[i] != "??";
        return m;
    }

    public static long Find(byte[] data)
    {
        for (long pos = 0; pos + Sig.Length <= data.Length; pos++)
        {
            if (data[pos] != Sig[0]) continue;
            bool ok = true;
            for (int i = 0; i < Sig.Length; i++)
            {
                if (Mask[i] && data[pos + i] != Sig[i]) { ok = false; break; }
            }
            if (ok) return pos;
        }
        return -1;
    }

    public static bool IsPatched(byte[] data, out long offset)
    {
        offset = Find(data);
        if (offset >= 0) return false;
        for (long pos = 0; pos + PatchBytes.Length <= data.Length; pos++)
        {
            if (data[pos] != PatchBytes[0]) continue;
            bool ok = true;
            for (int i = 0; i < PatchBytes.Length; i++)
            {
                if (data[pos + i] != PatchBytes[i]) { ok = false; break; }
            }
            if (ok) { offset = pos; return true; }
        }
        return false;
    }

    public static string BackupPath(string exe) { return exe + ".cyclesrx-orig"; }

    public static long Apply(string exe, Action<string> log)
    {
        byte[] data = File.ReadAllBytes(exe);
        long off = Find(data);
        if (off < 0)
        {
            long dummy;
            if (IsPatched(data, out dummy))
            {
                log("blender.exe is already patched, step skipped");
                return -1;
            }
            throw new InvalidOperationException(
                "function signature not found: this is a different Blender build");
        }
        string backup = BackupPath(exe);
        if (!File.Exists(backup))
        {
            File.Copy(exe, backup);
            log("blender.exe backup: " + backup);
        }
        Array.Copy(PatchBytes, 0, data, off, PatchBytes.Length);
        using (FileStream f = new FileStream(exe, FileMode.Open, FileAccess.Write, FileShare.Read))
        {
            f.Position = off;
            f.Write(data, (int)off, PatchBytes.Length);
        }
        log("interop gate patched at 0x" + off.ToString("X"));
        return off;
    }

    public static bool Revert(string exe, Action<string> log)
    {
        string backup = BackupPath(exe);
        if (!File.Exists(backup))
        {
            log("no blender.exe backup, nothing to revert");
            return false;
        }
        File.Copy(backup, exe, true);
        File.Delete(backup);
        log("blender.exe restored from backup");
        return true;
    }
}

static class Setup
{
    public const string Marker = ".cyclesrx";
    public const string MarkerIni = "setup.ini";

    public static string MarkerDir(string root) { return Path.Combine(root, Marker); }
    public static string BackupDir(string root) { return Path.Combine(MarkerDir(root), "backup"); }

    public static string Sha256(string path)
    {
        using (SHA256 sha = SHA256.Create())
        using (FileStream f = File.OpenRead(path))
        {
            byte[] h = sha.ComputeHash(f);
            StringBuilder sb = new StringBuilder();
            foreach (byte b in h) sb.Append(b.ToString("x2"));
            return sb.ToString();
        }
    }

    public static bool Writable(string dir)
    {
        try
        {
            string probe = Path.Combine(dir, ".cyclesrx-write-test");
            File.WriteAllText(probe, "ok");
            File.Delete(probe);
            return true;
        }
        catch { return false; }
    }

    static string shimHash;
    static string kernelHash;

    static string HashBytes(byte[] data)
    {
        using (SHA256 sha = SHA256.Create())
        {
            byte[] h = sha.ComputeHash(data);
            StringBuilder sb = new StringBuilder();
            foreach (byte b in h) sb.Append(b.ToString("x2"));
            return sb.ToString();
        }
    }

    public static bool Installed(BlenderInstall b)
    {
        if (b == null || b.Lib == null) return false;
        string shim = Path.Combine(b.Root, Payload.ShimFile);
        string kernel = Path.Combine(b.Lib, Payload.KernelFile);
        if (!File.Exists(shim) || !File.Exists(kernel)) return false;
        if (shimHash == null) shimHash = HashBytes(Payload.Shim);
        if (kernelHash == null) kernelHash = HashBytes(Payload.Kernel);
        return Sha256(shim) == shimHash && Sha256(kernel) == kernelHash;
    }

    
    public static string MetaWarning(BlenderInstall b)
    {
        string want = Payload.MetaField("blender_version");
        string wantHash = Payload.MetaField("blender_exe_sha256");
        string have = b.Version;
        if (want == null) return null;
        if (have == null) return "cannot read the blender.exe version";
        if (have == want) return null;

        
        
        if (have.StartsWith(want + ".") || want.StartsWith(have + "."))
        {
            return "kernel built for " + want + ", found " + have + " (patch level differs)";
        }
        return "kernel built for " + want + ", found " + have;
    }

    public static void Install(BlenderInstall b, bool patch, bool force,
                               Action<string> log, Action<int> progress)
    {
        if (!b.IsComplete)
        {
            throw new InvalidOperationException(
                "no Cycles in this folder (expected <version>\\scripts\\addons_core\\cycles\\lib)");
        }
        string warn = MetaWarning(b);
        if (warn != null && !force)
        {
            throw new InvalidOperationException("version mismatch: " + warn);
        }
        if (warn != null) log("warning: " + warn);

        if (!Writable(b.Root) || !Writable(b.Lib))
        {
            throw new UnauthorizedAccessException("no write access to " + b.Root);
        }

        Directory.CreateDirectory(BackupDir(b.Root));
        List<string> manifest = new List<string>();
        manifest.Add("installed=" + DateTime.Now.ToString("s"));
        manifest.Add("version=" + (b.Version ?? "?"));
        manifest.Add("root=" + b.Root);

        progress(10);
        string shimDst = Path.Combine(b.Root, Payload.ShimFile);
        CopyWithBackup(b.Root, shimDst, Payload.Shim, manifest, log);
        progress(45);

        string kernelDst = Path.Combine(b.Lib, Payload.KernelFile);
        CopyWithBackup(b.Root, kernelDst, Payload.Kernel, manifest, log);
        progress(70);

        if (patch)
        {
            try
            {
                long off = Patcher.Apply(b.Exe, log);
                manifest.Add("patched=1");
                if (off >= 0) manifest.Add("patchoffset=" + off.ToString("X"));
            }
            catch (Exception ex)
            {
                log("patch not applied: " + ex.Message);
                manifest.Add("patched=0");
            }
        }
        progress(90);

        File.WriteAllLines(Path.Combine(MarkerDir(b.Root), MarkerIni), manifest.ToArray(), Encoding.UTF8);
        progress(100);
        log("done, installed into " + b.Root);
    }

    static void CopyWithBackup(string root, string dst, byte[] content, List<string> manifest, Action<string> log)
    {
        string backup = null;
        if (File.Exists(dst))
        {
            string oldHash = Sha256(dst);
            backup = Path.Combine(BackupDir(root), Path.GetFileName(dst) + "." + oldHash.Substring(0, 8) + ".bak");
            if (!File.Exists(backup)) File.Copy(dst, backup);
            log("replaced " + Path.GetFileName(dst) + " (backup: " + Path.GetFileName(backup) + ")");
        }
        else
        {
            log("added " + Path.GetFileName(dst));
        }
        File.WriteAllBytes(dst, content);
        manifest.Add("file=" + dst + "|" + (backup ?? "") + "|" + Sha256(dst));
    }

    public static void Uninstall(BlenderInstall b, Action<string> log, Action<int> progress)
    {
        bool removed = false;
        progress(20);
        if (b != null && b.IsComplete)
        {
            removed |= RemoveOne(b.Lib, Payload.KernelFile, b.Root, log);
            removed |= RemoveOne(b.Root, Payload.ShimFile, b.Root, log);
            if (File.Exists(Patcher.BackupPath(b.Exe)))
            {
                Patcher.Revert(b.Exe, log);
                removed = true;
            }
        }
        progress(80);

        if (b != null && Directory.Exists(MarkerDir(b.Root)))
        {
            try { Directory.Delete(MarkerDir(b.Root), true); }
            catch (Exception ex) { log("cannot delete " + MarkerDir(b.Root) + ": " + ex.Message); }
        }
        progress(100);
        if (!removed) log("nothing to remove");
        else log("bundle removed");
    }

    static bool RemoveOne(string dir, string name, string root, Action<string> log)
    {
        string dst = Path.Combine(dir, name);
        if (!File.Exists(dst)) return false;

        string backup = FindBackup(root, name);
        if (backup != null)
        {
            File.Copy(backup, dst, true);
            log("restored " + name + " from backup");
        }
        else
        {
            File.Delete(dst);
            log("removed " + name);
        }
        return true;
    }

    static string FindBackup(string root, string name)
    {
        string bd = BackupDir(root);
        if (!Directory.Exists(bd)) return null;
        string[] files = Directory.GetFiles(bd, name + ".*.bak");
        if (files.Length == 0) return null;
        Array.Sort(files);
        return files[files.Length - 1];
    }
}

static class Cli
{
    public static int Run(string[] args)
    {
        try { Console.OutputEncoding = Encoding.UTF8; }
        catch { }
        string cmd = args[0].ToLowerInvariant().TrimStart('/');
        string dir = args.Length > 1 && !args[1].StartsWith("/") ? args[1] : null;
        bool force = Array.IndexOf(args, "/force") >= 0;
        bool patch = Array.IndexOf(args, "/patch") >= 0;

        try
        {
            if (cmd == "selftest")
            {
                List<BlenderInstall> list = dir != null
                    ? One(BlenderInstallOrNull(dir))
                    : Locator.FindAll();
                if (list.Count == 0)
                {
                    Console.WriteLine("Blender not found");
                    return 2;
                }
                foreach (BlenderInstall b in list)
                {
                    Console.WriteLine("root=" + b.Root);
                    Console.WriteLine("  version=" + b.Version);
                    Console.WriteLine("  lib=" + b.Lib);
                    Console.WriteLine("  kernel meta=" + Payload.MetaField("blender_version"));
                    Console.WriteLine("  warning=" + (Setup.MetaWarning(b) ?? "none"));
                    Console.WriteLine("  installed=" + Setup.Installed(b));
                    long off;
                    bool patched = File.Exists(Patcher.BackupPath(b.Exe))
                        && Patcher.IsPatched(File.ReadAllBytes(b.Exe), out off);
                    Console.WriteLine("  interop patched=" + patched);
                    Console.WriteLine("  writable=" + Setup.Writable(b.Root));
                }
                return 0;
            }

            if (cmd == "install" || cmd == "uninstall")
            {
                BlenderInstall b = BlenderInstallOrNull(dir);
                if (b == null)
                {
                    Console.WriteLine("Blender not found: " + (dir ?? "(no path given)"));
                    return 2;
                }
                Action<string> log = delegate(string s) { Console.WriteLine("  " + s); };
                Action<int> progress = delegate(int p) { };
                if (cmd == "install") Setup.Install(b, patch, force, log, progress);
                else Setup.Uninstall(b, log, progress);
                return 0;
            }

            Console.WriteLine("commands: /selftest [dir] | /install <dir> [/force] [/patch] | /uninstall <dir>");
            return 2;
        }
        catch (Exception ex)
        {
            Console.WriteLine("error: " + ex.Message);
            return 3;
        }
    }

    static List<BlenderInstall> One(BlenderInstall b)
    {
        List<BlenderInstall> list = new List<BlenderInstall>();
        if (b != null) list.Add(b);
        return list;
    }

    static BlenderInstall BlenderInstallOrNull(string dir)
    {
        return dir == null ? null : Locator.Probe(dir);
    }
}

class MainForm : Form
{
    const int SmallHeight = 124;
    const int FullHeight = 330;

    TextBox tbPath = new TextBox();
    Button btnBrowse = new Button();
    Button btnInstall = new Button();
    Button btnRemove = new Button();
    CheckBox chkPatch = new CheckBox();
    ProgressBar bar = new ProgressBar();
    Label lbStatus = new Label();
    Button btnDetails = new Button();
    LinkLabel linkElevate = new LinkLabel();
    TextBox log = new TextBox();
    Timer probe = new Timer();
    Timer confirm = new Timer();
    ToolTip tips = new ToolTip();
    BlenderInstall current;
    bool expanded;
    bool confirmInstall;
    bool confirmRemove;

    public MainForm()
    {
        Text = Payload.AppTitle;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(520, SmallHeight);
        Font = new Font("Segoe UI", 9f);
        AutoScaleMode = AutoScaleMode.Dpi;

        tbPath.SetBounds(12, 12, 396, 26);
        tbPath.Font = new Font("Segoe UI", 10f);
        tbPath.TextChanged += delegate { probe.Stop(); probe.Start(); };
        tbPath.KeyDown += delegate(object s, KeyEventArgs e)
        {
            if (e.KeyCode == Keys.Enter)
            {
                probe.Stop();
                Recheck();
                e.SuppressKeyPress = true;
            }
        };
        Controls.Add(tbPath);

        btnBrowse.Text = "...";
        btnBrowse.SetBounds(416, 11, 32, 28);
        btnBrowse.TabStop = false;
        tips.SetToolTip(btnBrowse, "Pick the folder where blender.exe lives");
        btnBrowse.Click += delegate { Browse(); };
        Controls.Add(btnBrowse);

        btnInstall.Text = "Install";
        btnInstall.SetBounds(12, 50, 110, 30);
        btnInstall.Click += delegate { Run(true); };
        Controls.Add(btnInstall);

        btnRemove.Text = "Remove";
        btnRemove.SetBounds(128, 50, 110, 30);
        btnRemove.Click += delegate { Run(false); };
        Controls.Add(btnRemove);

        chkPatch.Text = "Patch interop";
        chkPatch.SetBounds(252, 54, 170, 22);
        tips.SetToolTip(chkPatch, "Removes the viewport interop gate in blender.exe and keeps a copy next to it");
        Controls.Add(chkPatch);

        bar.SetBounds(12, 88, 496, 6);
        Controls.Add(bar);

        lbStatus.SetBounds(12, 100, 280, 18);
        lbStatus.ForeColor = SystemColors.GrayText;
        Controls.Add(lbStatus);

        linkElevate.Text = "Run as administrator";
        linkElevate.SetBounds(296, 100, 150, 18);
        linkElevate.Visible = false;
        linkElevate.LinkClicked += delegate { Elevate(); };
        Controls.Add(linkElevate);

        btnDetails.Text = "▾";
        btnDetails.SetBounds(486, 97, 22, 22);
        btnDetails.FlatStyle = FlatStyle.Flat;
        btnDetails.FlatAppearance.BorderSize = 0;
        btnDetails.TabStop = false;
        tips.SetToolTip(btnDetails, "Show details");
        btnDetails.Click += delegate { ToggleDetails(); };
        Controls.Add(btnDetails);

        log.Multiline = true;
        log.ReadOnly = true;
        log.ScrollBars = ScrollBars.Vertical;
        log.SetBounds(12, 122, 496, 196);
        log.Font = new Font("Consolas", 8.25f);
        log.Visible = false;
        Controls.Add(log);

        probe.Interval = 250;
        probe.Tick += delegate { probe.Stop(); Recheck(); };

        confirm.Interval = 4000;
        confirm.Tick += delegate { ResetConfirm(); Recheck(); };

        Load += delegate
        {
            if (tbPath.Text.Length == 0) Scan();
            else Recheck();
        };
    }

    public string StartPath
    {
        set { tbPath.Text = value; }
    }

    void Scan()
    {
        List<BlenderInstall> found = Locator.FindAll();
        BlenderInstall pick = null;
        foreach (BlenderInstall b in found)
        {
            if (Setup.Installed(b)) { pick = b; break; }
        }
        if (pick == null && found.Count > 0) pick = found[0];
        if (pick != null) tbPath.Text = pick.Root;
        Append("found " + found.Count + " install" + (found.Count == 1 ? "" : "s"));
        Recheck();
    }

    void Browse()
    {
        using (FolderBrowserDialog d = new FolderBrowserDialog())
        {
            d.Description = "Blender folder";
            if (tbPath.Text.Length > 0 && Directory.Exists(tbPath.Text)) d.SelectedPath = tbPath.Text;
            if (d.ShowDialog(this) == DialogResult.OK) tbPath.Text = d.SelectedPath;
        }
    }

    void Recheck()
    {
        string typed = tbPath.Text.Trim();
        current = typed.Length == 0 ? null : Locator.Probe(typed);

        if (current == null)
        {
            SetStatus(typed.Length == 0 ? "" : "not found", Color.Firebrick);
            btnInstall.Enabled = false;
            btnRemove.Enabled = false;
            linkElevate.Visible = false;
            return;
        }

        linkElevate.Visible = !Setup.Writable(current.Root);

        if (!current.IsComplete)
        {
            SetStatus(current.Version + ", no Cycles", Color.Firebrick);
            btnInstall.Enabled = false;
            btnRemove.Enabled = true;
            return;
        }

        string version = ShortVersion(current.Version);
        string built = Payload.MetaField("blender_version");
        bool installed = Setup.Installed(current);
        if (Setup.MetaWarning(current) != null)
        {
            SetStatus(version + ", kernel " + (built ?? "?") + (installed ? ", installed" : ""), Color.DarkOrange);
        }
        else if (installed)
        {
            SetStatus(version + ", installed", Color.DarkGreen);
        }
        else
        {
            SetStatus(version + ", ready", SystemColors.GrayText);
        }
        btnInstall.Enabled = true;
        btnRemove.Enabled = true;
    }

    static string ShortVersion(string version)
    {
        if (string.IsNullOrEmpty(version)) return "?";
        int cut = version.IndexOf(' ');
        return cut > 0 ? version.Substring(0, cut) : version;
    }

    void SetStatus(string text, Color color)
    {
        lbStatus.Text = text;
        lbStatus.ForeColor = color;
    }

    void Append(string line)
    {
        log.AppendText(line + "\r\n");
    }

    void Fail(string message)
    {
        Append("error: " + message);
        SetStatus("failed", Color.Firebrick);
        if (!expanded) ToggleDetails();
    }

    void Run(bool install)
    {
        if (current == null) return;

        if (install && Setup.MetaWarning(current) != null && !confirmInstall)
        {
            confirmInstall = true;
            btnInstall.Text = "Sure?";
            SetStatus("kernel " + (Payload.MetaField("blender_version") ?? "?") + ", click again to install", Color.DarkOrange);
            confirm.Stop();
            confirm.Start();
            return;
        }

        if (!install && !confirmRemove)
        {
            confirmRemove = true;
            btnRemove.Text = "Sure?";
            SetStatus("click again to remove", Color.DarkOrange);
            confirm.Stop();
            confirm.Start();
            return;
        }

        ResetConfirm();
        Busy(true);
        try
        {
            if (install) Setup.Install(current, chkPatch.Checked, true, Append, SetProgress);
            else Setup.Uninstall(current, Append, SetProgress);
        }
        catch (UnauthorizedAccessException)
        {
            Fail("No write access to this folder. Run as administrator.");
        }
        catch (Exception ex)
        {
            Fail(ex.Message);
        }
        finally
        {
            Busy(false);
            bar.Value = 0;
            Recheck();
        }
    }

    void ResetConfirm()
    {
        confirm.Stop();
        confirmInstall = false;
        confirmRemove = false;
        btnInstall.Text = "Install";
        btnRemove.Text = "Remove";
    }

    void Busy(bool busy)
    {
        tbPath.Enabled = !busy;
        btnBrowse.Enabled = !busy;
        btnInstall.Enabled = !busy;
        btnRemove.Enabled = !busy;
        chkPatch.Enabled = !busy;
        btnInstall.Text = busy ? "Working..." : "Install";
        Cursor = busy ? Cursors.WaitCursor : Cursors.Default;
        Application.DoEvents();
    }

    void SetProgress(int value)
    {
        bar.Value = Math.Max(0, Math.Min(100, value));
        Application.DoEvents();
    }

    void ToggleDetails()
    {
        expanded = !expanded;
        log.Visible = expanded;
        btnDetails.Text = expanded ? "▴" : "▾";
        tips.SetToolTip(btnDetails, expanded ? "Hide details" : "Show details");
        ClientSize = new Size(520, expanded ? FullHeight : SmallHeight);
    }

    void Elevate()
    {
        try
        {
            ProcessStartInfo psi = new ProcessStartInfo(Application.ExecutablePath);
            psi.Verb = "runas";
            psi.UseShellExecute = true;
            psi.Arguments = "\"" + tbPath.Text + "\"";
            Process.Start(psi);
            Close();
        }
        catch (Exception ex)
        {
            Fail(ex.Message);
        }
    }
}
