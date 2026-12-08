# Installing Git on Windows

## Method 1: Download from Official Website (Recommended)

1. Visit the official Git website: https://git-scm.com/download/win
2. The page should automatically detect your system and offer the appropriate download
3. Click on the download link to get the installer
4. Once downloaded, double-click the .exe file to start installation
5. Follow the installation wizard steps:
   - Choose installation location (default is usually fine)
   - Select components to install (the default selection is recommended)
   - Choose Git Bash editor (you can select your preferred text editor)
   - Configure Git settings as needed
6. Complete the installation

## Method 2: Using Package Managers

### Using Chocolatey:
If you have Chocolatey installed, run:
```
choco install git
```

### Using winget (Windows 10/11):
```
winget install Git.Git
```

## Verify Installation

After installation, open a new Command Prompt or PowerShell window and run:
```
git --version
```

You should see output similar to:
```
git version 2.43.0.windows.1
```

## Post-Installation Setup

Once Git is installed, you'll want to configure your identity:
```
git config --global user.name "Your Name"
git config --global user.email "your.email@example.com"
```

This completes the Git installation process.