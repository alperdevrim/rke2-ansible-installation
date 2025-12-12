#!/usr/bin/env python3

"""
RKE2 Cluster Manager
A unified tool for managing RKE2 Kubernetes clusters via Ansible
"""

import os
import sys
import re
import subprocess
import shutil
from datetime import datetime
from pathlib import Path
from typing import List, Tuple, Optional
import ipaddress


class Colors:
    """ANSI color codes for terminal output"""
    RED = '\033[0;31m'
    GREEN = '\033[0;32m'
    YELLOW = '\033[1;33m'
    BLUE = '\033[0;34m'
    NC = '\033[0m'  # No Color


class RKE2Manager:
    """Main RKE2 cluster management class"""

    def __init__(self):
        self.script_dir = Path(__file__).parent.resolve()
        self.inventory_file = self.script_dir / 'inventory' / 'hosts.yml'
        self.playbook_install = self.script_dir / 'playbooks' / 'rke2-install.yml'
        self.playbook_add_nodes = self.script_dir / 'playbooks' / 'rke2-add-nodes.yml'

    @staticmethod
    def print_header(text: str):
        """Print formatted header"""
        print(f"{Colors.BLUE}{'=' * 40}{Colors.NC}")
        print(f"{Colors.BLUE}{text}{Colors.NC}")
        print(f"{Colors.BLUE}{'=' * 40}{Colors.NC}")

    @staticmethod
    def print_success(text: str):
        """Print success message"""
        print(f"{Colors.GREEN}✓ {text}{Colors.NC}")

    @staticmethod
    def print_error(text: str):
        """Print error message"""
        print(f"{Colors.RED}✗ {text}{Colors.NC}")

    @staticmethod
    def print_info(text: str):
        """Print info message"""
        print(f"{Colors.YELLOW}{text}{Colors.NC}")

    @staticmethod
    def validate_ip(ip: str) -> bool:
        """Validate IP address format"""
        try:
            ipaddress.IPv4Address(ip)
            return True
        except ValueError:
            return False

    @staticmethod
    def validate_positive_integer(value: str, minimum: int = 0) -> bool:
        """Validate positive integer"""
        try:
            num = int(value)
            return num >= minimum
        except ValueError:
            return False

    def get_user_input(self, prompt: str, validator=None, error_msg: str = "Invalid input") -> str:
        """Get and validate user input"""
        while True:
            try:
                value = input(f"{Colors.YELLOW}{prompt}{Colors.NC}").strip()
                if validator is None or validator(value):
                    return value
                self.print_error(error_msg)
            except (KeyboardInterrupt, EOFError):
                print()
                self.print_info("Operation cancelled")
                sys.exit(0)

    def get_integer_input(self, prompt: str, minimum: int = 0) -> int:
        """Get integer input from user"""
        value = self.get_user_input(
            prompt,
            lambda x: self.validate_positive_integer(x, minimum),
            f"Please enter a valid number (minimum {minimum})"
        )
        return int(value)

    def get_ip_input(self, prompt: str, existing_ips: List[str] = None) -> str:
        """Get and validate IP address input"""
        if existing_ips is None:
            existing_ips = []

        while True:
            ip = self.get_user_input(
                prompt,
                self.validate_ip,
                "Invalid IP address format. Please try again."
            )

            if ip in existing_ips:
                self.print_error(f"IP address {ip} already exists in the configuration")
                continue

            return ip

    def get_ssh_key_path(self) -> str:
        """Get and validate SSH key path"""
        default_key = str(Path.home() / '.ssh' / 'id_rsa')
        max_retries = 3
        retry_count = 0

        while retry_count < max_retries:
            prompt = f"Enter SSH private key path [{default_key}]: "
            ssh_key = input(f"{Colors.YELLOW}{prompt}{Colors.NC}").strip()

            if not ssh_key:
                ssh_key = default_key

            # Expand ~ to home directory
            ssh_key = os.path.expanduser(ssh_key)
            ssh_key_path = Path(ssh_key)

            if not ssh_key_path.exists():
                self.print_error(f"SSH key file not found: {ssh_key}")
                retry_count += 1
                if retry_count < max_retries:
                    retry = input(f"{Colors.YELLOW}Try a different path? (y/n): {Colors.NC}").lower()
                    if retry != 'y':
                        self.print_error("Cannot proceed without valid SSH key")
                        sys.exit(1)
                continue

            # Check and fix permissions
            current_perms = oct(ssh_key_path.stat().st_mode)[-3:]
            if current_perms not in ['600', '400']:
                self.print_info(f"SSH key has insecure permissions: {current_perms}")
                try:
                    ssh_key_path.chmod(0o600)
                    self.print_success("SSH key permissions corrected to 600")
                except Exception as e:
                    self.print_error(f"Failed to set SSH key permissions: {e}")
                    sys.exit(1)

            self.print_success(f"SSH key: {ssh_key}")
            return ssh_key

        self.print_error("Maximum retry attempts reached")
        sys.exit(1)

    def check_ansible(self) -> bool:
        """Check if Ansible is installed and version is adequate"""
        if not shutil.which('ansible-playbook'):
            self.print_error("ansible-playbook command not found. Please install Ansible first.")
            return False

        try:
            result = subprocess.run(
                ['ansible-playbook', '--version'],
                capture_output=True,
                text=True
            )
            # Extract version number (e.g., "2.9.1")
            match = re.search(r'(\d+)\.(\d+)', result.stdout)
            if match:
                major, minor = int(match.group(1)), int(match.group(2))
                version = f"{major}.{minor}"

                if major < 2 or (major == 2 and minor < 9):
                    self.print_error(f"Ansible version {version} detected. Minimum required version is 2.9")
                    return False

                self.print_success(f"Ansible version {version} detected")
            return True
        except Exception as e:
            self.print_error(f"Error checking Ansible version: {e}")
            return False

    def setup_new_cluster(self):
        """Setup a new RKE2 cluster"""
        self.print_header("RKE2 Cluster Setup")
        print("This will help you set up a new RKE2 Kubernetes cluster.")
        print("It will collect configuration and generate an Ansible inventory file.\n")

        # Get configuration
        master_count = self.get_integer_input("Enter number of master nodes (minimum 1): ", minimum=1)
        self.print_success(f"Master count: {master_count}")

        worker_count = self.get_integer_input("Enter number of worker nodes (minimum 0): ", minimum=0)
        self.print_success(f"Worker count: {worker_count}")

        # Collect master IPs
        print(f"\n{Colors.BLUE}Collecting Master Node IP Addresses:{Colors.NC}")
        master_ips = []
        all_ips = []

        for i in range(1, master_count + 1):
            node_name = f"master{i:02d}"
            ip = self.get_ip_input(f"Enter IP address for {node_name}: ", all_ips)
            master_ips.append(ip)
            all_ips.append(ip)
            self.print_success(f"{node_name}: {ip}")

        # Collect worker IPs
        worker_ips = []
        if worker_count > 0:
            print(f"\n{Colors.BLUE}Collecting Worker Node IP Addresses:{Colors.NC}")
            for i in range(1, worker_count + 1):
                node_name = f"worker{i:02d}"
                ip = self.get_ip_input(f"Enter IP address for {node_name}: ", all_ips)
                worker_ips.append(ip)
                all_ips.append(ip)
                self.print_success(f"{node_name}: {ip}")

        # Get SSH configuration
        ssh_user = self.get_user_input("\nEnter SSH username for all nodes: ", lambda x: len(x) > 0, "Username cannot be empty")
        self.print_success(f"SSH username: {ssh_user}")

        ssh_key = self.get_ssh_key_path()

        python_interpreter = input(f"{Colors.YELLOW}Enter Python interpreter path [/usr/bin/python3]: {Colors.NC}").strip()
        if not python_interpreter:
            python_interpreter = "/usr/bin/python3"
        self.print_success(f"Python interpreter: {python_interpreter}")

        # Generate inventory file
        self.generate_inventory(master_ips, worker_ips, ssh_user, ssh_key, python_interpreter)

        # Display summary
        self.display_setup_summary(master_count, worker_count, master_ips, worker_ips, ssh_user, ssh_key, python_interpreter)

        # Run Ansible playbook
        self.run_install_playbook(master_ips, ssh_user, ssh_key)

    def generate_inventory(self, master_ips: List[str], worker_ips: List[str],
                          ssh_user: str, ssh_key: str, python_interpreter: str):
        """Generate Ansible inventory file"""
        self.print_info(f"\nGenerating inventory file: {self.inventory_file}")

        # Create inventory directory
        self.inventory_file.parent.mkdir(parents=True, exist_ok=True)

        # Build inventory content
        inventory_content = f"""all:
  vars:
    ansible_python_interpreter: {python_interpreter}
    ansible_user: {ssh_user}
    ansible_ssh_private_key_file: {ssh_key}
  children:
    masters:
      hosts:
"""

        # Add master nodes
        for i, ip in enumerate(master_ips, 1):
            inventory_content += f"""        master{i:02d}:
          ansible_host: {ip}
"""

        # Add workers section
        inventory_content += """    workers:
      hosts:
"""

        # Add worker nodes
        for i, ip in enumerate(worker_ips, 1):
            inventory_content += f"""        worker{i:02d}:
          ansible_host: {ip}
"""

        # Write to file
        try:
            with open(self.inventory_file, 'w') as f:
                f.write(inventory_content)
            self.print_success("Inventory file generated successfully")
        except Exception as e:
            self.print_error(f"Failed to write inventory file: {e}")
            sys.exit(1)

    def display_setup_summary(self, master_count: int, worker_count: int,
                             master_ips: List[str], worker_ips: List[str],
                             ssh_user: str, ssh_key: str, python_interpreter: str):
        """Display configuration summary"""
        self.print_header("Configuration Summary")

        print(f"\n{Colors.BLUE}Cluster Configuration:{Colors.NC}")
        print(f"  Master nodes: {master_count}")
        print(f"  Worker nodes: {worker_count}")

        print(f"\n{Colors.BLUE}Master Nodes:{Colors.NC}")
        for i, ip in enumerate(master_ips, 1):
            print(f"  master{i:02d}: {ip}")

        if worker_count > 0:
            print(f"\n{Colors.BLUE}Worker Nodes:{Colors.NC}")
            for i, ip in enumerate(worker_ips, 1):
                print(f"  worker{i:02d}: {ip}")

        print(f"\n{Colors.BLUE}Connection Settings:{Colors.NC}")
        print(f"  SSH User: {ssh_user}")
        print(f"  SSH Key: {ssh_key}")
        print(f"  Python: {python_interpreter}")

        print(f"\n{Colors.BLUE}Generated Files:{Colors.NC}")
        print(f"  Inventory: {self.inventory_file}\n")

    def run_install_playbook(self, master_ips: List[str], ssh_user: str, ssh_key: str):
        """Run the Ansible playbook for installation"""
        confirm = input(f"{Colors.YELLOW}Do you want to proceed with the installation? (y/n): {Colors.NC}").lower()

        if confirm != 'y':
            self.print_info("Installation cancelled. Inventory file has been generated.")
            self.print_info(f"You can run it manually later with:")
            print(f"  ansible-playbook -i {self.inventory_file} {self.playbook_install}")
            return

        self.print_header("Running RKE2 Installation")

        # Check Ansible
        if not self.check_ansible():
            sys.exit(1)

        # Run playbook
        try:
            result = subprocess.run(
                ['ansible-playbook', '-i', str(self.inventory_file), str(self.playbook_install)],
                cwd=str(self.script_dir)
            )

            if result.returncode == 0:
                self.print_success("RKE2 cluster installation completed successfully!")
                print()
                self.print_header("Next Steps")
                print(f"1. SSH to the primary master node ({master_ips[0]})")
                print("2. Access the kubeconfig at: /etc/rancher/rke2/rke2.yaml")
                print("3. Set up kubectl:")
                print("   export KUBECONFIG=/etc/rancher/rke2/rke2.yaml")
                print("   /var/lib/rancher/rke2/bin/kubectl get nodes")
                print()
                print("Or copy kubeconfig to your local machine:")
                print(f"   scp -i {ssh_key} {ssh_user}@{master_ips[0]}:/etc/rancher/rke2/rke2.yaml ~/.kube/rke2-config")

                # Platform-specific sed command
                if sys.platform == 'darwin':
                    print(f"   sed -i '' 's/127.0.0.1/{master_ips[0]}/g' ~/.kube/rke2-config")
                else:
                    print(f"   sed -i 's/127.0.0.1/{master_ips[0]}/g' ~/.kube/rke2-config")

                print("   export KUBECONFIG=~/.kube/rke2-config")
                print()
            else:
                self.print_error("RKE2 installation failed. Check the output above for details.")
                sys.exit(1)

        except Exception as e:
            self.print_error(f"Error running Ansible playbook: {e}")
            sys.exit(1)

    def add_nodes(self):
        """Add nodes to an existing cluster"""
        self.print_header("Add Nodes to RKE2 Cluster")
        print("This will help you add new nodes to your existing RKE2 cluster.")
        print("It will update the inventory file and run the add-nodes playbook.\n")

        # Check if inventory exists
        if not self.inventory_file.exists():
            self.print_error(f"Inventory file not found: {self.inventory_file}")
            print()
            print("It looks like you don't have an existing cluster set up.")
            print("Please run option 1 to create a cluster first.")
            return

        self.print_success("Found existing inventory file")

        # Parse existing inventory
        existing_master_count, existing_worker_count, existing_ips = self.parse_inventory()
        self.print_success(f"Found {existing_master_count} master(s) and {existing_worker_count} worker(s) in existing cluster")

        # Select node type
        node_type = self.select_node_type()

        # Get number of nodes to add
        node_count = self.get_integer_input(f"\nHow many {node_type} nodes do you want to add (minimum 1)? ", minimum=1)
        self.print_success(f"Adding {node_count} {node_type} node(s)")

        # Get starting number
        start_num = existing_master_count + 1 if node_type == 'master' else existing_worker_count + 1

        # Collect IP addresses
        print(f"\n{Colors.BLUE}Collecting IP Addresses for New {node_type.capitalize()} Nodes:{Colors.NC}")
        new_node_ips = []
        new_node_names = []

        for i in range(node_count):
            node_name = f"{node_type}{start_num + i:02d}"
            ip = self.get_ip_input(f"Enter IP address for {node_name}: ", existing_ips + new_node_ips)
            new_node_ips.append(ip)
            new_node_names.append(node_name)
            self.print_success(f"{node_name}: {ip}")

        # Update inventory
        self.update_inventory(node_type, new_node_names, new_node_ips)

        # Display summary
        self.display_add_nodes_summary(
            node_type, node_count,
            existing_master_count, existing_worker_count,
            new_node_names, new_node_ips
        )

        # Run playbook
        self.run_add_nodes_playbook(new_node_names)

    def parse_inventory(self) -> Tuple[int, int, List[str]]:
        """Parse existing inventory file"""
        self.print_info("Parsing existing inventory...")

        existing_ips = []
        master_count = 0
        worker_count = 0
        in_masters = False
        in_workers = False

        try:
            with open(self.inventory_file, 'r') as f:
                for line in f:
                    line = line.strip()

                    if re.match(r'^masters:\s*$', line):
                        in_masters = True
                        in_workers = False
                    elif re.match(r'^workers:\s*$', line):
                        in_masters = False
                        in_workers = True
                    elif 'ansible_host:' in line:
                        # Extract IP
                        match = re.search(r'ansible_host:\s*(\S+)', line)
                        if match:
                            existing_ips.append(match.group(1))

                        if in_masters:
                            master_count += 1
                        elif in_workers:
                            worker_count += 1

            return master_count, worker_count, existing_ips

        except Exception as e:
            self.print_error(f"Error parsing inventory: {e}")
            sys.exit(1)

    def select_node_type(self) -> str:
        """Select node type to add"""
        while True:
            print(f"\n{Colors.YELLOW}What type of nodes do you want to add?{Colors.NC}")
            print("  1) Master nodes (for HA)")
            print("  2) Worker nodes")

            choice = input("Enter choice (1 or 2): ").strip()

            if choice == '1':
                self.print_success("Selected: Master nodes")
                return 'master'
            elif choice == '2':
                self.print_success("Selected: Worker nodes")
                return 'worker'
            else:
                self.print_error("Invalid choice. Please enter 1 or 2")

    def update_inventory(self, node_type: str, new_node_names: List[str], new_node_ips: List[str]):
        """Update inventory file with new nodes"""
        self.print_info(f"\nUpdating inventory file: {self.inventory_file}")

        # Create backup
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = self.inventory_file.with_suffix(f'.yml.backup.{timestamp}')

        try:
            shutil.copy2(self.inventory_file, backup_file)
            self.print_success("Created backup of inventory file")

            # Cleanup old backups (keep last 5)
            self.cleanup_old_backups()

        except Exception as e:
            self.print_error(f"Failed to create backup: {e}")
            sys.exit(1)

        # Read existing inventory
        try:
            with open(self.inventory_file, 'r') as f:
                lines = f.readlines()
        except Exception as e:
            self.print_error(f"Failed to read inventory: {e}")
            sys.exit(1)

        # Update inventory
        new_lines = []
        in_masters_section = False
        masters_hosts_found = False

        if node_type == 'master':
            # Add to masters section
            for line in lines:
                new_lines.append(line)

                if re.match(r'^\s*masters:\s*$', line):
                    in_masters_section = True
                elif re.match(r'^\s*hosts:\s*$', line) and in_masters_section:
                    masters_hosts_found = True
                elif re.match(r'^\s*workers:\s*$', line):
                    # Insert new masters before workers section
                    if masters_hosts_found:
                        for i, node_name in enumerate(new_node_names):
                            new_lines.append(f"        {node_name}:\n")
                            new_lines.append(f"          ansible_host: {new_node_ips[i]}\n")
                    in_masters_section = False
        else:
            # Add to workers section (append to end)
            new_lines = lines
            for i, node_name in enumerate(new_node_names):
                new_lines.append(f"        {node_name}:\n")
                new_lines.append(f"          ansible_host: {new_node_ips[i]}\n")

        # Write updated inventory
        try:
            with open(self.inventory_file, 'w') as f:
                f.writelines(new_lines)
            self.print_success("Inventory file updated successfully")
        except Exception as e:
            self.print_error(f"Failed to update inventory: {e}")
            self.print_info(f"Restoring from backup: {backup_file}")
            try:
                shutil.copy2(backup_file, self.inventory_file)
            except:
                pass
            sys.exit(1)

    def cleanup_old_backups(self, keep_count: int = 5):
        """Cleanup old backup files"""
        backup_pattern = str(self.inventory_file.with_suffix('.yml.backup.*'))
        backup_dir = self.inventory_file.parent

        # Find all backup files
        backups = sorted(
            [f for f in backup_dir.glob('hosts.yml.backup.*')],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )

        # Remove old backups
        if len(backups) > keep_count:
            removed_count = 0
            for backup in backups[keep_count:]:
                try:
                    backup.unlink()
                    removed_count += 1
                except:
                    pass

            if removed_count > 0:
                self.print_info(f"Cleaned up {removed_count} old backup(s)")

    def display_add_nodes_summary(self, node_type: str, node_count: int,
                                 existing_master_count: int, existing_worker_count: int,
                                 new_node_names: List[str], new_node_ips: List[str]):
        """Display summary for add nodes operation"""
        self.print_header("Configuration Summary")

        print(f"\n{Colors.BLUE}Operation:{Colors.NC} Add {node_count} {node_type} node(s) to existing cluster")

        print(f"\n{Colors.BLUE}Existing Cluster:{Colors.NC}")
        print(f"  Masters: {existing_master_count}")
        print(f"  Workers: {existing_worker_count}")

        print(f"\n{Colors.BLUE}New Nodes to Add:{Colors.NC}")
        for i, node_name in enumerate(new_node_names):
            print(f"  {node_name}: {new_node_ips[i]}")

        print(f"\n{Colors.BLUE}After Addition:{Colors.NC}")
        if node_type == 'master':
            print(f"  Masters: {existing_master_count + node_count}")
            print(f"  Workers: {existing_worker_count}")
        else:
            print(f"  Masters: {existing_master_count}")
            print(f"  Workers: {existing_worker_count + node_count}")

        print(f"\n{Colors.BLUE}Updated Inventory:{Colors.NC}")
        print(f"  File: {self.inventory_file}\n")

    def run_add_nodes_playbook(self, new_node_names: List[str]):
        """Run the add-nodes playbook"""
        confirm = input(f"{Colors.YELLOW}Do you want to proceed with adding these nodes? (y/n): {Colors.NC}").lower()

        if confirm != 'y':
            self.print_info("Operation cancelled. Inventory file has been updated.")
            limit_string = ','.join(new_node_names)
            self.print_info(f"You can run the playbook manually later with:")
            print(f"  ansible-playbook -i {self.inventory_file} {self.playbook_add_nodes} --limit {limit_string}")
            return

        self.print_header("Adding Nodes to RKE2 Cluster")

        # Check Ansible
        if not self.check_ansible():
            sys.exit(1)

        # Build limit string
        limit_string = ','.join(new_node_names)

        print(f"\n{Colors.BLUE}Running: ansible-playbook -i {self.inventory_file} {self.playbook_add_nodes} --limit {limit_string}{Colors.NC}\n")

        # Run playbook
        try:
            result = subprocess.run(
                ['ansible-playbook', '-i', str(self.inventory_file),
                 str(self.playbook_add_nodes), '--limit', limit_string],
                cwd=str(self.script_dir)
            )

            if result.returncode == 0:
                self.print_success("Nodes added successfully to the cluster!")
                print()
                self.print_header("Next Steps")
                print("1. Verify the new nodes have joined:")
                print("   kubectl get nodes -o wide")
                print()
                print("2. Check node status:")
                print(f"   kubectl describe node {new_node_names[0]}")
                print()

                if 'master' in new_node_names[0]:
                    print("3. Verify etcd cluster health:")
                    print("   kubectl get endpoints -n kube-system")
                    print()

                print("Backup of previous inventory saved with timestamp suffix")
                print()
            else:
                self.print_error("Failed to add nodes. Check the output above for details.")
                print()
                self.print_info("Your inventory file has been updated, but the Ansible playbook failed.")

                # Offer to rollback
                rollback = input(f"{Colors.YELLOW}Would you like to restore the previous inventory? (y/n): {Colors.NC}").lower()

                if rollback == 'y':
                    backup_dir = self.inventory_file.parent
                    backups = sorted(
                        [f for f in backup_dir.glob('hosts.yml.backup.*')],
                        key=lambda x: x.stat().st_mtime,
                        reverse=True
                    )

                    if backups:
                        latest_backup = backups[0]
                        try:
                            shutil.copy2(latest_backup, self.inventory_file)
                            self.print_success("Inventory restored from backup")
                        except Exception as e:
                            self.print_error(f"Failed to restore inventory: {e}")
                    else:
                        self.print_error("No backup file found")
                else:
                    self.print_info(f"You can manually restore from: {self.inventory_file.parent}/hosts.yml.backup.*")
                    self.print_info(f"Or retry with: ansible-playbook -i {self.inventory_file} {self.playbook_add_nodes} --limit {limit_string}")

                sys.exit(1)

        except Exception as e:
            self.print_error(f"Error running Ansible playbook: {e}")
            sys.exit(1)

    def show_menu(self):
        """Display main menu and handle user selection"""
        while True:
            self.print_header("RKE2 Cluster Manager")
            print("\nPlease select an option:")
            print("  1) Setup new RKE2 cluster")
            print("  2) Add nodes to existing cluster")
            print("  3) Exit")
            print()

            choice = input(f"{Colors.YELLOW}Enter your choice (1-3): {Colors.NC}").strip()

            if choice == '1':
                print()
                self.setup_new_cluster()
                break
            elif choice == '2':
                print()
                self.add_nodes()
                break
            elif choice == '3':
                self.print_info("Exiting...")
                sys.exit(0)
            else:
                self.print_error("Invalid choice. Please enter 1, 2, or 3")
                print()


def main():
    """Main entry point"""
    try:
        manager = RKE2Manager()
        manager.show_menu()
    except KeyboardInterrupt:
        print()
        print(f"{Colors.YELLOW}Operation cancelled by user{Colors.NC}")
        sys.exit(0)
    except Exception as e:
        print(f"{Colors.RED}Unexpected error: {e}{Colors.NC}")
        sys.exit(1)


if __name__ == '__main__':
    main()
