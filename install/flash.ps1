param(
    [Parameter(Position=0, Mandatory=$true)][ValidateSet('list','check','write')][string]$Action,
    [string]$Image,
    [string]$Checksum,
    [string]$Signature,
    [string]$AllowedSigners,
    [string]$Signer,
    [string]$Device
)
$ErrorActionPreference = 'Stop'
$Asked = @('Signature','AllowedSigners','Signer' | Where-Object { $PSBoundParameters.ContainsKey($_) }).Count
$Unsigned = 'Подписи нет: сумма ловит битый файл, но не докажет, кто выпустил образ.'


if ($Action -eq 'write' -and -not ('FlashDevice' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
public static class FlashDevice {
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern SafeFileHandle CreateFile(string path, uint access, int share,
        IntPtr security, int mode, int flags, IntPtr template);
    [DllImport("kernel32.dll", SetLastError=true)]
    static extern bool DeviceIoControl(SafeFileHandle h, uint code, byte[] query,
        int length, [Out] byte[] output, int size, out int count, IntPtr asyncPtr);
    static byte[] Query(SafeFileHandle h, uint code, int minimum, byte[] input=null) {
        byte[] result = new byte[4096];
        int count;
        if (!DeviceIoControl(h, code, input, input == null ? 0 : input.Length,
                result, result.Length, out count, IntPtr.Zero) || count < minimum)
            throw new IOException("Не удалось проверить или заблокировать устройство");
        Array.Resize(ref result, count);
        return result;
    }
    [DllImport("kernel32.dll", SetLastError=true)]
    static extern bool ReadFile(SafeFileHandle h, IntPtr buffer, int size, out int read, IntPtr overlapped);

    public static void Verify(string path, int number, string serial, FileStream source, int sector, int physical) {
        const int block = 1048576;
        int alignment = Math.Max(sector, physical);
        if (sector <= 0 || physical <= 0 || alignment > block || block % alignment != 0 || block % sector != 0)
            throw new IOException(Unverified);
        using (var h = Open(path, number, false, serial, true)) {
            source.Position = 0;
            byte[] expected = new byte[block], actual = new byte[block];
            IntPtr memory = Marshal.AllocHGlobal(block + alignment - 1);
            try {
                long start = memory.ToInt64();
                IntPtr aligned = new IntPtr((start + alignment - 1) & ~((long)alignment - 1));
                while (source.Position < source.Length) {
                    int count = (int)Math.Min(block, source.Length - source.Position);
                    int filled = 0;
                    while (filled < count) {
                        int n = source.Read(expected, filled, count - filled);
                        if (n == 0) throw new IOException("Чтение образа оборвалось.");
                        filled += n;
                    }
                    int size = ((count + sector - 1) / sector) * sector, read;
                    if (!ReadFile(h, aligned, size, out read, IntPtr.Zero) || read != size)
                        throw new IOException(Unverified);
                    Marshal.Copy(aligned, actual, 0, count);
                    for (int i = 0; i < count; i++)
                        if (actual[i] != expected[i]) throw new IOException("Данные на флешке отличаются от образа.");
                }
            } finally { Marshal.FreeHGlobal(memory); }
        }
    }
    const int FILE_FLAG_NO_BUFFERING = 0x20000000;
    const string Busy = "Флешка открыта. Отключи её в проводнике, из компьютера не вынимай.";
    const string Unverified = "Записано, перечитать с самой флешки не удалось.";
    public static SafeFileHandle Open(string path, int number, bool volume, string serial, bool verify) {
        var h = CreateFile(path, verify ? 0x80000000u : 0xc0000000u, 3, IntPtr.Zero, 3,
                           verify ? FILE_FLAG_NO_BUFFERING : 0, IntPtr.Zero);
        if (h.IsInvalid) {
            int error = Marshal.GetLastWin32Error();
            h.Dispose();
            if (verify) throw new IOException(Unverified);
            if (volume || error == 32 || error == 33) throw new IOException(Busy);
            throw new System.ComponentModel.Win32Exception(error);
        }
        try {
            var id = Query(h, 0x2d1080, 12);
            if (BitConverter.ToInt32(id, 4) != number) throw new IOException("Диск сменился");
            if (volume) {
                try { Query(h, 0x90018, 0); } // FSCTL_LOCK_VOLUME
                catch (IOException ex) { throw new IOException(Busy, ex); }
            }
            else {
                // IOCTL_STORAGE_QUERY_PROPERTY, StorageDeviceProperty
                var desc = Query(h, 0x2d1400, 36, new byte[12]);
                int offset = BitConverter.ToInt32(desc, 24);
                if (desc[10] != 1 || BitConverter.ToInt32(desc, 28) != 7 || offset < 36 ||
                    offset >= desc.Length || System.Text.Encoding.ASCII.GetString(desc, offset,
                    desc.Length-offset).Split('\0')[0].Trim() != serial.Trim())
                    throw new IOException("Не подтверждена съёмная USB-флешка");
            }
            return h;
        } catch { h.Dispose(); throw; }
    }
}
'@
}

function Get-UsbDisks {
    Get-Disk | Where-Object { $_.BusType -eq 'USB' -and $_.IsBoot -eq $false -and
        $_.IsSystem -eq $false -and $_.IsOffline -eq $false } | ForEach-Object {
        $disk = $_
        $drive = Get-CimInstance Win32_DiskDrive -Filter "Index=$($disk.Number)"
        if ($drive.Capabilities -notcontains 7 -or $drive.MediaType -ne 'Removable Media' -or
            [string]::IsNullOrWhiteSpace($disk.FriendlyName) -or $disk.FriendlyName -match '\p{Cc}') { return }
        $labels = if ($Action -eq 'list') { @(Get-Partition -DiskNumber $disk.Number -ErrorAction SilentlyContinue |
            Get-Volume -ErrorAction SilentlyContinue | ForEach-Object { $_.FileSystemLabel } | Where-Object { $_ }) }
        [pscustomobject]@{ Number=$disk.Number; Path="\\.\PhysicalDrive$($disk.Number)";
            Name=$disk.FriendlyName; Size=[long]$disk.Size; Serial=[string]$disk.SerialNumber;
            Sector=$disk.LogicalSectorSize; Physical=$disk.PhysicalSectorSize;
            Content=$(if ($labels.Count) { $labels -join ', ' } else { 'разделы/данные' }) }
    }
}

function Assert-Arguments {
    foreach ($pair in @(@('Image',$Image),@('Checksum',$Checksum))) {
        if ([string]::IsNullOrWhiteSpace($pair[1])) { throw "Нужен параметр $($pair[0])." }
    }
    $given = @(@($Signature,$AllowedSigners,$Signer) | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }).Count
    if (($Asked -or $given) -and $given -ne 3) { throw 'Для подписи нужны все три: Signature, AllowedSigners и Signer.' }
}

function Get-LocalFile([string]$Value) {
    $item = Get-Item -LiteralPath $Value -Force
    if ($item -isnot [IO.FileInfo]) { throw "Укажи путь к файлу на компьютере: $Value" }
    return $item.FullName
}

function Test-Image {
    Assert-Arguments
    $imagePath = Get-LocalFile $Image
    $sumPath = Get-LocalFile $Checksum
    $bytes = [IO.File]::ReadAllBytes($sumPath)
    $sumText = [Text.Encoding]::ASCII.GetString($bytes)
    $match = [regex]::Match($sumText, '\A([0-9a-fA-F]{64}) [ *][^\r\n]+\r?\n?\z')
    if (-not $match.Success) { throw 'Файл суммы имеет неверный формат.' }
    if ($Signer) {
        $sigPath = Get-LocalFile $Signature
        $keyPath = Get-LocalFile $AllowedSigners
        # Их в системе бывает два: встроенный и поставленный отдельно.
        $tool = (Get-Command ssh-keygen.exe -CommandType Application | Select-Object -First 1).Source
        $start = [Diagnostics.ProcessStartInfo]::new($tool)
        if ($Signer -notmatch '^[a-zA-Z0-9@._+-]+$') { throw 'Проверь имя подписанта.' }
        $start.Arguments = '-Y verify -f "{0}" -I "{1}" -n file -s "{2}"' -f $keyPath,$Signer,$sigPath
        $start.RedirectStandardInput = $true; $start.UseShellExecute = $false
        $process = [Diagnostics.Process]::Start($start)
        $process.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
        $process.StandardInput.Close(); $process.WaitForExit()
        if ($process.ExitCode -ne 0) { throw 'Подпись не подтверждена доверенным ключом.' }
    }
    $stream = [IO.File]::Open($imagePath, 'Open', 'Read', 'Read')
    try {
        $hasher = [Security.Cryptography.SHA256]::Create()
        try { $hash = [BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
        finally { $hasher.Dispose() }
        if (!$stream.Length -or $hash -ne $match.Groups[1].Value.ToLowerInvariant()) { throw 'SHA-256 образа не совпал.' }
        $stream.Position = 0
        return $stream
    } catch { $stream.Dispose(); throw }
}

function Find-SelectedDisk {
    $list = @(Get-UsbDisks)
    $found = @($list | Where-Object { [string]$_.Number -ceq $Device })
    if ($found.Count -ne 1) { throw 'Съёмный USB диск не найден.' }
    $chosen = $found[0]
    if (@($list | Where-Object { $_.Name -ceq $chosen.Name }).Count -ne 1) {
        throw 'Названия дисков совпадают. Отключи лишнюю флешку.'
    }
    if ([string]::IsNullOrWhiteSpace($chosen.Serial)) { throw 'Нет серийного номера.' }
    return $chosen
}

function Assert-SameDisk($Before, $After) {
    foreach ($field in 'Number','Path','Name','Size','Serial') {
        if ($Before.$field -cne $After.$field) { throw 'Флешка изменилась. Начни заново.' }
    }
}

function Write-Image {
    if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected -or $Host.Name -ne 'ConsoleHost') { throw 'Подтверждение возможно только в терминале.' }
    $selected = Find-SelectedDisk
    if (-not $Signer) { Write-Host $Unsigned }
    Write-Host "Диск $($selected.Name), $($selected.Size) байт, номер $($selected.Number). Всё сотрётся."
    if ((Read-Host 'Для записи набери название диска') -cne $selected.Name) {
        throw 'Название не совпало. Запись отменена.'
    }
    $source = Test-Image
    try {
        if ($source.Length -gt $selected.Size) { throw 'Образ больше флешки.' }
        Assert-SameDisk $selected (Find-SelectedDisk)
        $locks = @()
        $handle = [FlashDevice]::Open($selected.Path, $selected.Number, $false, $selected.Serial, $false)
        try {
            $parts = Get-Partition -DiskNumber $selected.Number
            foreach ($part in $parts) {
                foreach ($path in $part.AccessPaths) {
                    if ($path -and $path.StartsWith('\\?\Volume{')) {
                        $locks += [FlashDevice]::Open($path.TrimEnd('\'), $selected.Number, $true, '', $false)
                    }
                }
            }
            Assert-SameDisk $selected (Find-SelectedDisk)
            $target = [IO.FileStream]::new($handle, [IO.FileAccess]::ReadWrite, 1048576, $false)
            try {
                $source.CopyTo($target, 1048576)
                $target.Flush($true)
            } finally { $target.Dispose() }
            $handle.Dispose()
            Assert-SameDisk $selected (Find-SelectedDisk)
            [FlashDevice]::Verify($selected.Path, $selected.Number, $selected.Serial, $source,
                                  $selected.Sector, $selected.Physical)
        } finally {
            $handle.Dispose()
            foreach ($lock in $locks) { $lock.Dispose() }
        }
    } finally { $source.Dispose() }
    Write-Host 'Запись завершена, прочитанные данные совпали с образом.'
}

try {
    switch ($Action) {
        'list' { Get-UsbDisks | Format-Table Number,Name,Size,Content -AutoSize }
        'check' { $source = Test-Image; $source.Dispose(); Write-Host $(if ($Signer) { 'Подпись и SHA-256 совпали.' } else { "SHA-256 совпал. $Unsigned" }) }
        'write' { Write-Image }
    }
} catch { [Console]::Error.WriteLine("ОТКАЗ: $($_.Exception.Message)"); exit 1 }
