// CyclesRX Setup — графический установщик/патчер/удалятор для gfx803-комплекта.
//
// Один exe, внутри лежат ядро kernel_gfx803.fatbin.zst, мета и шим amdhip64_6.dll.
// Умеет: найти установленный Blender, поставить комплект, снять его, а по желанию
// снять апстримный гейт HIP-GL interop в blender.exe (обратимо).
//
// Есть тихий режим для тестов и CI:
//   CyclesRX-Setup.exe /selftest [каталог]
//   CyclesRX-Setup.exe /install <каталог> [/force] [/patch] [/quiet]
//   CyclesRX-Setup.exe /uninstall <каталог> [/quiet]
// Коды возврата: 0 — успех, 2 — отказ (версия/мета), 3 — ошибка ввода-вывода.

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
        if (args.Length > 0)
        {
            AttachConsole(-1);
            return Cli.Run(args);
        }

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new MainForm());
        return 0;
    }
}

/* ------------------------------------------------------------------ payload */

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
                throw new InvalidOperationException("в exe нет ресурса " + resource);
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

    /* Мета — маленький JSON, полноценный парсер не нужен: берём два поля. */
    public static string MetaField(string name)
    {
        Match m = Regex.Match(MetaText, "\"" + name + "\"\\s*:\\s*\"([^\"]*)\"");
        return m.Success ? m.Groups[1].Value : null;
    }
}

/* ------------------------------------------------------------------ blender */

class BlenderInstall
{
    public string Root;      // каталог с blender.exe
    public string Exe;       // <root>\blender.exe
    public string Version;   // FileVersion, как его показывает установщик
    public string VersionDir;// <root>\<версия>
    public string Lib;       // ...\scripts\addons_core\cycles\lib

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

/* ------------------------------------------------------------------ patcher */

/* Снимает апстримный гейт HIP-GL interop в готовом blender.exe.
 * Функция HIPDevice::should_use_graphics_interop скомпилирована как «всегда false»,
 * её пролог и заменяется на проверку типа устройства. Обратимо: копия рядом. */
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
                log("blender.exe уже пропатчен, шаг пропущен");
                return -1;
            }
            throw new InvalidOperationException(
                "сигнатура функции не найдена: это другая сборка Blender");
        }
        string backup = BackupPath(exe);
        if (!File.Exists(backup))
        {
            File.Copy(exe, backup);
            log("копия blender.exe: " + backup);
        }
        Array.Copy(PatchBytes, 0, data, off, PatchBytes.Length);
        using (FileStream f = new FileStream(exe, FileMode.Open, FileAccess.Write, FileShare.Read))
        {
            f.Position = off;
            f.Write(data, (int)off, PatchBytes.Length);
        }
        log("interop-гейт снят (смещение 0x" + off.ToString("X") + ")");
        return off;
    }

    public static bool Revert(string exe, Action<string> log)
    {
        string backup = BackupPath(exe);
        if (!File.Exists(backup))
        {
            log("копии blender.exe нет, патч откатывать нечем");
            return false;
        }
        File.Copy(backup, exe, true);
        File.Delete(backup);
        log("blender.exe восстановлен из копии");
        return true;
    }
}

/* ------------------------------------------------------------------ installer */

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

    public static bool Installed(BlenderInstall b)
    {
        if (b == null || b.Lib == null) return false;
        return File.Exists(Path.Combine(b.Root, Payload.ShimFile))
            && File.Exists(Path.Combine(b.Lib, Payload.KernelFile));
    }

    /* Возвращает предупреждение или null, если мета сходится с этой сборкой. */
    public static string MetaWarning(BlenderInstall b)
    {
        string want = Payload.MetaField("blender_version");
        string wantHash = Payload.MetaField("blender_exe_sha256");
        string have = b.Version;
        if (want == null) return null;
        if (have == null) return "версию blender.exe прочитать не удалось";
        if (have == want) return null;

        // 5.3 против 5.3.1: разные сборки, но FileVersion у них совпадает,
        // поэтому patch-уровень считаем совместимым и только предупреждаем.
        if (have.StartsWith(want + ".") || want.StartsWith(have + "."))
        {
            return "ядро собрано для " + want + ", у вас " + have + " (отличается patch-уровень)";
        }
        return "ядро собрано для " + want + ", у вас " + have;
    }

    public static void Install(BlenderInstall b, bool patch, bool force,
                               Action<string> log, Action<int> progress)
    {
        if (!b.IsComplete)
        {
            throw new InvalidOperationException(
                "в каталоге нет Cycles (ожидался <версия>\\scripts\\addons_core\\cycles\\lib)");
        }
        string warn = MetaWarning(b);
        if (warn != null && !force)
        {
            throw new InvalidOperationException("версия не совпала: " + warn);
        }
        if (warn != null) log("внимание: " + warn);

        if (!Writable(b.Root) || !Writable(b.Lib))
        {
            throw new UnauthorizedAccessException("нет прав на запись в " + b.Root);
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
                log("патч не применён: " + ex.Message);
                manifest.Add("patched=0");
            }
        }
        progress(90);

        File.WriteAllLines(Path.Combine(MarkerDir(b.Root), MarkerIni), manifest.ToArray(), Encoding.UTF8);
        progress(100);
        log("готово: комплект стоит в " + b.Root);
    }

    static void CopyWithBackup(string root, string dst, byte[] content, List<string> manifest, Action<string> log)
    {
        string backup = null;
        if (File.Exists(dst))
        {
            string oldHash = Sha256(dst);
            backup = Path.Combine(BackupDir(root), Path.GetFileName(dst) + "." + oldHash.Substring(0, 8) + ".bak");
            if (!File.Exists(backup)) File.Copy(dst, backup);
            log("перезаписан " + Path.GetFileName(dst) + " (копия: " + Path.GetFileName(backup) + ")");
        }
        else
        {
            log("добавлен " + Path.GetFileName(dst));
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
            catch (Exception ex) { log("не удалось удалить " + MarkerDir(b.Root) + ": " + ex.Message); }
        }
        progress(100);
        if (!removed) log("удалять было нечего");
        else log("комплект снят");
    }

    static bool RemoveOne(string dir, string name, string root, Action<string> log)
    {
        string dst = Path.Combine(dir, name);
        if (!File.Exists(dst)) return false;

        string backup = FindBackup(root, name);
        if (backup != null)
        {
            File.Copy(backup, dst, true);
            log("восстановлен " + name + " из копии");
        }
        else
        {
            File.Delete(dst);
            log("удалён " + name);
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

/* ------------------------------------------------------------------ cli */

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
                    Console.WriteLine("Blender не найден");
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
                    Console.WriteLine("не найден Blender: " + (dir ?? "(путь не задан)"));
                    return 2;
                }
                Action<string> log = delegate(string s) { Console.WriteLine("  " + s); };
                Action<int> progress = delegate(int p) { };
                if (cmd == "install") Setup.Install(b, patch, force, log, progress);
                else Setup.Uninstall(b, log, progress);
                return 0;
            }

            Console.WriteLine("команды: /selftest [dir] | /install <dir> [/force] [/patch] | /uninstall <dir>");
            return 2;
        }
        catch (Exception ex)
        {
            Console.WriteLine("ошибка: " + ex.Message);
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

/* ------------------------------------------------------------------ gui */

class MainForm : Form
{
    ComboBox cbFound = new ComboBox();
    TextBox tbPath = new TextBox();
    Label lbStatus = new Label();
    CheckBox chkPatch = new CheckBox();
    Button btnBrowse = new Button();
    Button btnRescan = new Button();
    Button btnInstall = new Button();
    Button btnRemove = new Button();
    Button btnElevate = new Button();
    Button btnClose = new Button();
    ProgressBar bar = new ProgressBar();
    TextBox log = new TextBox();
    BlenderInstall current;

    public MainForm()
    {
        Text = Payload.AppTitle + " — установка в Blender";
        ClientSize = new Size(660, 520);
        MinimumSize = new Size(660, 520);
        StartPosition = FormStartPosition.CenterScreen;
        Font = new Font("Segoe UI", 9f);

        Label title = new Label();
        title.Text = "CyclesRX: Cycles на gfx803 (Polaris) в Blender 5.3";
        title.Font = new Font("Segoe UI", 12f, FontStyle.Bold);
        title.SetBounds(16, 12, 620, 26);
        Controls.Add(title);

        Label sub = new Label();
        sub.Text = "Ставит два файла: шим HIP 6 → HIP 5.7 и собранное ядро Cycles. " +
                   "По желанию снимает гейт вьюпортного interop в blender.exe.";
        sub.SetBounds(16, 40, 620, 36);
        Controls.Add(sub);

        GroupBox gb = new GroupBox();
        gb.Text = "Blender";
        gb.SetBounds(16, 84, 628, 150);
        Controls.Add(gb);

        Label l1 = new Label(); l1.Text = "Найденные:"; l1.SetBounds(14, 24, 80, 20); gb.Controls.Add(l1);
        cbFound.SetBounds(100, 21, 400, 24);
        cbFound.DropDownStyle = ComboBoxStyle.DropDownList;
        cbFound.SelectedIndexChanged += delegate { if (cbFound.SelectedItem != null) { tbPath.Text = cbFound.SelectedItem.ToString().Split(new string[] { "  (" }, StringSplitOptions.None)[0]; } };
        gb.Controls.Add(cbFound);
        btnRescan.Text = "Найти";
        btnRescan.SetBounds(510, 20, 100, 26);
        btnRescan.Click += delegate { Scan(); };
        gb.Controls.Add(btnRescan);

        Label l2 = new Label(); l2.Text = "Путь:"; l2.SetBounds(14, 60, 80, 20); gb.Controls.Add(l2);
        tbPath.SetBounds(100, 57, 400, 24);
        tbPath.TextChanged += delegate { Recheck(); };
        gb.Controls.Add(tbPath);
        btnBrowse.Text = "Обзор…";
        btnBrowse.SetBounds(510, 56, 100, 26);
        btnBrowse.Click += delegate { Browse(); };
        gb.Controls.Add(btnBrowse);

        lbStatus.SetBounds(14, 92, 596, 46);
        lbStatus.ForeColor = Color.FromArgb(80, 80, 80);
        gb.Controls.Add(lbStatus);

        chkPatch.Text = "Снять гейт вьюпортного interop в blender.exe (обратимо)";
        chkPatch.SetBounds(16, 244, 500, 22);
        Controls.Add(chkPatch);

        btnInstall.Text = "Установить";
        btnInstall.SetBounds(16, 276, 150, 34);
        btnInstall.Click += delegate { Run(true); };
        Controls.Add(btnInstall);

        btnRemove.Text = "Удалить";
        btnRemove.SetBounds(176, 276, 150, 34);
        btnRemove.Click += delegate { Run(false); };
        Controls.Add(btnRemove);

        btnElevate.Text = "От администратора";
        btnElevate.SetBounds(336, 276, 150, 34);
        btnElevate.Click += delegate { Elevate(); };
        Controls.Add(btnElevate);

        btnClose.Text = "Закрыть";
        btnClose.SetBounds(496, 276, 148, 34);
        btnClose.Click += delegate { Close(); };
        Controls.Add(btnClose);

        bar.SetBounds(16, 320, 628, 16);
        Controls.Add(bar);

        log.Multiline = true;
        log.ReadOnly = true;
        log.ScrollBars = ScrollBars.Vertical;
        log.SetBounds(16, 344, 628, 160);
        log.BackColor = Color.White;
        log.Font = new Font("Consolas", 8.5f);
        Controls.Add(log);

        Load += delegate { Scan(); };
    }

    void Scan()
    {
        cbFound.Items.Clear();
        List<BlenderInstall> list = Locator.FindAll();
        foreach (BlenderInstall b in list) cbFound.Items.Add(b.Display);
        if (list.Count > 0)
        {
            cbFound.SelectedIndex = 0;
            tbPath.Text = list[0].Root;
        }
        Append("найдено установок Blender: " + list.Count);
        Recheck();
    }

    void Browse()
    {
        using (FolderBrowserDialog d = new FolderBrowserDialog())
        {
            d.Description = "Каталог Blender (там, где blender.exe)";
            if (tbPath.Text.Length > 0 && Directory.Exists(tbPath.Text)) d.SelectedPath = tbPath.Text;
            if (d.ShowDialog(this) == DialogResult.OK)
            {
                tbPath.Text = d.SelectedPath;
            }
        }
    }

    void Recheck()
    {
        current = Locator.Probe(tbPath.Text);
        if (current == null)
        {
            lbStatus.Text = "Blender не найден по этому пути";
            lbStatus.ForeColor = Color.Firebrick;
            btnInstall.Enabled = false;
            btnRemove.Enabled = false;
            return;
        }
        string warn = Setup.MetaWarning(current);
        bool installed = Setup.Installed(current);
        StringBuilder sb = new StringBuilder();
        sb.Append("Blender " + (current.Version ?? "?") + ", ядро в комплекте: " +
                  (Payload.MetaField("blender_version") ?? "?"));
        if (warn != null) sb.Append("\r\nВнимание: " + warn);
        else sb.Append("\r\nВерсия совпадает с метой ядра");
        sb.Append(installed ? ", комплект уже стоит" : ", комплекта нет");
        lbStatus.Text = sb.ToString();
        lbStatus.ForeColor = warn == null ? Color.DarkGreen : Color.DarkOrange;
        btnInstall.Enabled = current.IsComplete;
        btnRemove.Enabled = true;
    }

    void Append(string s)
    {
        log.AppendText(s + "\r\n");
    }

    void Run(bool install)
    {
        if (current == null) return;
        if (install)
        {
            string warn = Setup.MetaWarning(current);
            string q = "Установить комплект в:\r\n" + current.Root;
            if (warn != null) q += "\r\n\r\n" + warn + "\r\nПродолжить всё равно?";
            if (MessageBox.Show(this, q, Payload.AppTitle,
                MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return;
        }
        else
        {
            if (MessageBox.Show(this, "Удалить комплект из:\r\n" + current.Root +
                "\r\n\r\nФайлы, которые были до установки, вернутся из копий.",
                Payload.AppTitle, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return;
        }

        SetBusy(true);
        bool patch = chkPatch.Checked && install;
        try
        {
            if (install) Setup.Install(current, patch, true, Append, SetProgress);
            else Setup.Uninstall(current, Append, SetProgress);
        }
        catch (UnauthorizedAccessException)
        {
            Append("нет прав на запись. Нажмите «От администратора» и повторите.");
        }
        catch (Exception ex)
        {
            Append("ошибка: " + ex.Message);
        }
        finally
        {
            SetBusy(false);
            bar.Value = 0;
            Recheck();
        }
    }

    void SetBusy(bool busy)
    {
        btnInstall.Enabled = !busy;
        btnRemove.Enabled = !busy;
        btnBrowse.Enabled = !busy;
        btnRescan.Enabled = !busy;
        chkPatch.Enabled = !busy;
        Cursor = busy ? Cursors.WaitCursor : Cursors.Default;
        Application.DoEvents();
    }

    void SetProgress(int p)
    {
        bar.Value = Math.Max(0, Math.Min(100, p));
        Application.DoEvents();
    }

    void Elevate()
    {
        try
        {
            ProcessStartInfo psi = new ProcessStartInfo(Application.ExecutablePath);
            psi.Verb = "runas";
            psi.UseShellExecute = true;
            if (tbPath.Text.Length > 0) psi.Arguments = "\"" + tbPath.Text + "\"";
            Process.Start(psi);
            Close();
        }
        catch (Exception ex)
        {
            Append("не удалось перезапуститься от администратора: " + ex.Message);
        }
    }
}
