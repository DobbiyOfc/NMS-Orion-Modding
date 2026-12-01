using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using Microsoft.Win32;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.UI.Views;

public partial class SetupWizardView : UserControl
{
    private MainWindowViewModel? _vm;
    private StudioSettingsService? _settings;
    private OrionCliService? _cli;
    private int _step = 1;

    public event EventHandler? SetupCompleted;

    public SetupWizardView()
    {
        InitializeComponent();
    }

    public void Initialize(MainWindowViewModel vm, StudioSettingsService settings, OrionCliService cli)
    {
        _vm = vm;
        _settings = settings;
        _cli = cli;

        var currentDir = string.IsNullOrWhiteSpace(settings.Current.NmsGameDir)
            ? StudioSettingsService.DetectNmsGameDir()
            : settings.Current.NmsGameDir;
        GameDirTextBox.Text = currentDir;
        RefreshGameStatus(currentDir);
        RefreshDllStatus(currentDir);
        GoToStep(1, animate: false);
    }

    public void PlayEntranceAnimation()
    {
        Opacity = 0;
        var fade = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(220))
        {
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut }
        };
        BeginAnimation(OpacityProperty, fade);
    }

    private void GoToStep(int step, bool animate = true)
    {
        _step = Math.Clamp(step, 1, 3);
        Step1Panel.Visibility = _step == 1 ? Visibility.Visible : Visibility.Collapsed;
        Step2Panel.Visibility = _step == 2 ? Visibility.Visible : Visibility.Collapsed;
        Step3Panel.Visibility = _step == 3 ? Visibility.Visible : Visibility.Collapsed;

        BackButton.Visibility = _step > 1 ? Visibility.Visible : Visibility.Collapsed;
        NextButton.Content = _step == 3 ? "Open Orion Studio" : "Continue";
        StepCounterText.Text = $"STEP {_step} OF 3";

        var activeBrush = new SolidColorBrush((Color)ColorConverter.ConvertFromString(_step == 3 ? "#4ADE80" : "#E2E8F0"));
        var doneBrush = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#38BDF8"));
        var dimBrush = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#272B36"));

        Bar1.Background = _step > 1 ? doneBrush : activeBrush;
        Bar2.Background = _step == 2 ? activeBrush : (_step > 2 ? doneBrush : dimBrush);
        Bar3.Background = _step == 3 ? activeBrush : dimBrush;

        if (_step == 2) RefreshDllStatus(GameDirTextBox.Text.Trim());
        if (_step == 3) UpdateSummary();

        if (animate)
        {
            StepContentHost.Opacity = 0;
            StepSlideTransform.X = 14;
            var fade = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(180)) { EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut } };
            var slide = new DoubleAnimation(14, 0, TimeSpan.FromMilliseconds(200)) { EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut } };
            StepContentHost.BeginAnimation(OpacityProperty, fade);
            StepSlideTransform.BeginAnimation(TranslateTransform.XProperty, slide);
        }
    }

    private void RefreshGameStatus(string dir)
    {
        var exe = string.IsNullOrWhiteSpace(dir) ? string.Empty : Path.Combine(dir.Trim(), "Binaries", "NMS.exe");
        if (File.Exists(exe))
        {
            GameStatusDot.Fill = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#4ADE80"));
            GameStatusText.Text = $"Verified: {exe}";
            GameStatusText.Foreground = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#4ADE80"));
        }
        else
        {
            GameStatusDot.Fill = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#FBBF24"));
            GameStatusText.Text = "NMS.exe not found yet — browse or click Auto-Detect.";
            GameStatusText.Foreground = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#94A3B8"));
        }
    }

    private void RefreshDllStatus(string dir)
    {
        if (string.IsNullOrWhiteSpace(dir))
        {
            DllStatusText.Text = "Game folder not set.";
            return;
        }
        var bin = Path.Combine(dir.Trim(), "Binaries");
        var hasWinmm = File.Exists(Path.Combine(bin, "winmm.dll"));
        var hasCore = File.Exists(Path.Combine(bin, "OrionCore.dll")) || File.Exists(Path.Combine(dir.Trim(), "GAMEDATA", "MODS", "OrionCore.dll"));
        if (hasWinmm && hasCore)
        {
            DllStatusText.Text = "✓ Runtime DLLs installed";
            DllStatusText.Foreground = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#4ADE80"));
            InstallDllsButton.Content = "Reinstall DLLs";
        }
        else
        {
            DllStatusText.Text = "Runtime DLLs not installed yet";
            DllStatusText.Foreground = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#FBBF24"));
            InstallDllsButton.Content = "Install Runtime DLLs";
        }
    }

    private void UpdateSummary()
    {
        var dir = GameDirTextBox.Text.Trim();
        var hasExe = !string.IsNullOrWhiteSpace(dir) && File.Exists(Path.Combine(dir, "Binaries", "NMS.exe"));
        SummaryGameText.Text = hasExe ? $"✓ Game folder: {dir}" : "• Game folder not set (configure anytime in Settings)";
        SummaryGameText.Foreground = new SolidColorBrush((Color)ColorConverter.ConvertFromString(hasExe ? "#4ADE80" : "#94A3B8"));

        var bin = string.IsNullOrWhiteSpace(dir) ? "" : Path.Combine(dir, "Binaries");
        var hasWinmm = !string.IsNullOrEmpty(bin) && File.Exists(Path.Combine(bin, "winmm.dll"));
        SummaryDllText.Text = hasWinmm ? "✓ Runtime DLLs installed (winmm.dll + OrionCore)" : "• Runtime DLLs skipped (install anytime via Tools Hub)";
        SummaryDllText.Foreground = new SolidColorBrush((Color)ColorConverter.ConvertFromString(hasWinmm ? "#4ADE80" : "#94A3B8"));
    }

    private void OnGameDirTextChanged(object sender, TextChangedEventArgs e) => RefreshGameStatus(GameDirTextBox.Text);

    private void OnAutoDetectGameDirClick(object sender, RoutedEventArgs e)
    {
        var detected = StudioSettingsService.DetectNmsGameDir();
        if (!string.IsNullOrWhiteSpace(detected))
        {
            GameDirTextBox.Text = detected;
            RefreshGameStatus(detected);
        }
    }

    private void OnBrowseGameDirClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog { Title = "Select No Man's Sky Installation Folder" };
        if (dlg.ShowDialog() == true)
        {
            GameDirTextBox.Text = dlg.FolderName;
            RefreshGameStatus(dlg.FolderName);
        }
    }

    private async void OnInstallDllsClick(object sender, RoutedEventArgs e)
    {
        if (_cli is null || _settings is null) return;
        SaveGameDir();
        InstallDllsButton.IsEnabled = false;
        DllStatusText.Text = "Installing winmm.dll and OrionCore.dll...";
        DllStatusText.Foreground = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#38BDF8"));
        try
        {
            var res = await _cli.RunOrionAsync(["install", "--game-dir", GameDirTextBox.Text.Trim()]);
            if (res.ExitCode == 0)
            {
                RefreshDllStatus(GameDirTextBox.Text.Trim());
            }
            else
            {
                DllStatusText.Text = $"Install returned code {res.ExitCode}: {res.StdErr.Trim()}";
                DllStatusText.Foreground = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#F87171"));
            }
        }
        catch (Exception ex)
        {
            DllStatusText.Text = $"Install failed: {ex.Message}";
            DllStatusText.Foreground = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#F87171"));
        }
        finally
        {
            InstallDllsButton.IsEnabled = true;
        }
    }

    private void SaveGameDir()
    {
        if (_settings is null || _vm is null) return;
        var dir = GameDirTextBox.Text.Trim();
        if (!string.IsNullOrWhiteSpace(dir))
        {
            _vm.Backstage.NmsGameDir = dir;
            _vm.Backstage.SaveSettingsCommand.Execute(null);
        }
    }

    private void OnBackClick(object sender, RoutedEventArgs e) => GoToStep(_step - 1);

    private void OnNextClick(object sender, RoutedEventArgs e)
    {
        if (_step == 1)
        {
            SaveGameDir();
            GoToStep(2);
        }
        else if (_step == 2)
        {
            GoToStep(3);
        }
        else
        {
            FinishSetup();
        }
    }

    private void OnSkipClick(object sender, RoutedEventArgs e) => FinishSetup();

    private void FinishSetup()
    {
        SaveGameDir();
        if (_settings is not null)
        {
            var cfg = _settings.Load();
            cfg.OnboardingCompleted = true;
            _settings.Save(cfg);
        }

        var fadeOut = new DoubleAnimation(1, 0, TimeSpan.FromMilliseconds(180))
        {
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseIn }
        };
        fadeOut.Completed += (_, _) =>
        {
            Visibility = Visibility.Collapsed;
            SetupCompleted?.Invoke(this, EventArgs.Empty);
        };
        BeginAnimation(OpacityProperty, fadeOut);
    }

    private void OnMinimizeClick(object sender, RoutedEventArgs e)
    {
        if (Window.GetWindow(this) is Window w) w.WindowState = WindowState.Minimized;
    }

    private void OnMaximizeClick(object sender, RoutedEventArgs e)
    {
        if (Window.GetWindow(this) is Window w)
            w.WindowState = w.WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
    }

    private void OnCloseClick(object sender, RoutedEventArgs e) => Window.GetWindow(this)?.Close();
}
