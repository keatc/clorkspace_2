#!/usr/bin/env python3
"""
SAMBA Share File Lister
Lists files and their details from a SAMBA share on the local network.
"""

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

try:
    from smbclient import scandir, stat, register_session
    from smbprotocol.exceptions import SMBException
except ImportError:
    print("Error: smbprotocol library not found.")
    print("Install it with: pip install smbprotocol")
    sys.exit(1)


def load_credentials(credentials_file='files/credentials.txt'):
    """
    Load credentials from a file.

    Expected format:
        Line 1: username
        Line 2: password

    Returns:
        tuple: (username, password) or (None, None) if file not found
    """
    try:
        with open(credentials_file, 'r') as f:
            lines = [line.strip() for line in f.readlines()]
            if len(lines) >= 2:
                return lines[0], lines[1]
            elif len(lines) == 1:
                return lines[0], ""
            else:
                return None, None
    except FileNotFoundError:
        return None, None
    except Exception as e:
        print(f"Warning: Error reading credentials file: {e}", file=sys.stderr)
        return None, None


def format_size(size_bytes):
    """Convert bytes to human-readable format."""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"


def format_timestamp(timestamp):
    """Convert timestamp to readable format."""
    return datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d %H:%M:%S')


def list_files(server, share, path, username=None, password=None, domain=None, recursive=False, output_type='print', output_file=None):
    """
    List files from a SAMBA share.

    Args:
        server: SMB server address (IP or hostname)
        share: Share name
        path: Path within the share
        username: Username for authentication (None for guest)
        password: Password for authentication
        domain: Domain name (optional)
        recursive: Whether to list files recursively
        output_type: Output format ('print' or 'csv')
        output_file: Output filename for CSV format (defaults to {share}.csv)
    """
    # Register session for authentication
    if username:
        register_session(
            server,
            username=username,
            password=password or "",
            auth_protocol="ntlm"
        )

    # Construct UNC path
    unc_path = f"\\\\{server}\\{share}\\{path.lstrip('/')}"
    # Base path for calculating relative paths (just server and share)
    base_unc_path = f"\\\\{server}\\{share}"

    try:
        if output_type == 'csv':
            # Set default output file if not specified
            if output_file is None:
                output_file = f"{share}.csv"

            # Collect data for CSV output
            file_data = []
            print(f"\nCollecting files from: {unc_path}")
            _list_directory(unc_path, recursive=recursive, output_type='csv',
                          file_data=file_data, base_path=base_unc_path)

            # Sort by Modified date (newest first) - Modified is at index 4
            file_data.sort(key=lambda x: x[4], reverse=True)

            # Write to CSV file
            with open(output_file, 'w', newline='', encoding='utf-8') as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow(['Path', 'Type', 'Size (Bytes)', 'Size (Human)', 'Modified'])
                writer.writerows(file_data)

            print(f"Results written to: {output_file}")
            print(f"Total files/directories: {len(file_data)}")
        else:
            # Print to console
            print(f"\nListing files from: {unc_path}\n")
            print(f"{'Name':<40} {'Type':<10} {'Size':<15} {'Modified':<20}")
            print("-" * 90)
            _list_directory(unc_path, recursive=recursive, output_type='print')

    except SMBException as e:
        print(f"Error accessing SMB share: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}", file=sys.stderr)
        sys.exit(1)


def _list_directory(path, recursive=False, indent=0, output_type='print', file_data=None, base_path=None):
    """Internal function to list directory contents."""
    try:
        for entry in scandir(path):
            # Get file stats
            entry_stats = stat(entry.path)

            # Get basic info
            file_type = "DIR" if entry.is_dir() else "FILE"
            size_bytes = entry_stats.st_size if not entry.is_dir() else 0
            size_human = format_size(size_bytes) if not entry.is_dir() else "-"
            modified = format_timestamp(entry_stats.st_mtime)

            if output_type == 'csv':
                # Calculate relative path by removing base UNC path
                relative_path = entry.path
                if base_path:
                    # Remove the base path (\\server\share) to get relative path
                    relative_path = entry.path.replace(base_path, '').lstrip('\\')

                # Add to CSV data list
                if file_data is not None:
                    file_data.append([
                        relative_path,
                        file_type,
                        size_bytes,
                        size_human,
                        modified
                    ])
            else:
                # Print to console
                name = "  " * indent + entry.name
                print(f"{name:<40} {file_type:<10} {size_human:<15} {modified:<20}")

            # Recurse into subdirectories if requested
            if recursive and entry.is_dir():
                _list_directory(entry.path, recursive=True, indent=indent + 1,
                              output_type=output_type, file_data=file_data, base_path=base_path)

    except PermissionError:
        if output_type == 'print':
            print(f"{'  ' * indent}[Permission Denied]")
    except Exception as e:
        if output_type == 'print':
            print(f"{'  ' * indent}[Error: {e}]")


def main():
    parser = argparse.ArgumentParser(
        description="List files from a SAMBA share on the local network",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Credentials:
  Credentials can be provided via:
  1. A 'credentials.txt' file in the current directory (format: username on line 1, password on line 2)
  2. Command-line arguments -u/--username and -p/--password (overrides credentials.txt)

Examples:
  # List files with guest access
  %(prog)s 192.168.1.100 public

  # List files with credentials from credentials.txt
  %(prog)s 192.168.1.100 private

  # List files with command-line authentication (overrides credentials.txt)
  %(prog)s 192.168.1.100 private -u myuser -p mypassword

  # List specific directory recursively
  %(prog)s 192.168.1.100 shared -d /documents -r

  # Export results to CSV file (creates shared.csv)
  %(prog)s 192.168.1.100 shared -o csv

  # Export to custom CSV filename
  %(prog)s 192.168.1.100 shared -o csv -f my_files.csv -r
        """
    )

    parser.add_argument(
        "server",
        help="SMB server address (IP address or hostname)"
    )

    parser.add_argument(
        "share",
        help="Share name"
    )

    parser.add_argument(
        "-d", "--directory",
        default="",
        help="Directory path within the share (default: root)"
    )

    parser.add_argument(
        "-u", "--username",
        help="Username for authentication (omit for guest access)"
    )

    parser.add_argument(
        "-p", "--password",
        help="Password for authentication"
    )

    parser.add_argument(
        "--domain",
        help="Domain name (optional)"
    )

    parser.add_argument(
        "-r", "--recursive",
        action="store_true",
        help="List files recursively"
    )

    parser.add_argument(
        "-o", "--output-type",
        choices=["print", "csv"],
        default="print",
        help="Output type: 'print' to console (default) or 'csv' to file"
    )

    parser.add_argument(
        "-f", "--output-file",
        default=None,
        help="Output CSV filename (default: {share}.csv)"
    )

    args = parser.parse_args()

    # Try to load credentials from file first
    file_username, file_password = load_credentials()

    # Use command-line arguments if provided, otherwise fall back to file credentials
    username = args.username if args.username else file_username
    password = args.password if args.password else file_password

    # If username is provided but password isn't, prompt for it
    if username and not password:
        from getpass import getpass
        password = getpass(f"Password for {username}: ")

    list_files(
        server=args.server,
        share=args.share,
        path=args.directory,
        username=username,
        password=password,
        domain=args.domain,
        recursive=args.recursive,
        output_type=args.output_type,
        output_file=args.output_file
    )


if __name__ == "__main__":
    main()
