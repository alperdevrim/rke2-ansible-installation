# RKE2 Cluster Automation with Ansible

Automated deployment and management of production-ready RKE2 (Rancher Kubernetes Engine 2) clusters using Ansible.

[![Ansible](https://img.shields.io/badge/ansible-2.9+-green.svg)](https://www.ansible.com/)
[![RKE2](https://img.shields.io/badge/RKE2-latest-orange.svg)](https://docs.rke2.io/)
[![Python](https://img.shields.io/badge/python-3.6+-blue.svg)](https://www.python.org/)

## Quick Start

```bash
# Make the manager executable
chmod +x rke2-manager.py

# Run the interactive manager
./rke2-manager.py
```

Select option 1 to create a new cluster, or option 2 to add nodes to an existing cluster.

## What is RKE2?

RKE2 is a security-focused Kubernetes distribution that:
- Provides FIPS 140-2 and CIS Kubernetes Benchmark compliance
- Uses containerd instead of Docker
- Focuses on security and simplicity
- Is production-ready out of the box

## Features

- **Interactive Python Manager**: Menu-driven interface with robust validation
- **IP Address Validation**: Uses Python's `ipaddress` library for proper validation
- **SSH Key Auto-Fix**: Automatically corrects SSH key permissions
- **Ansible Version Check**: Ensures Ansible 2.9+ is installed
- **Automatic Backups**: Inventory backups with rotation (keeps last 5)
- **Rollback Support**: Interactive restore on playbook failure
- **Cross-Platform**: Works on macOS, Linux, and WSL
- **High Availability**: Multi-master cluster support with embedded etcd

## Prerequisites

### Control Machine

- **OS**: Linux, macOS, or WSL2
- **Ansible**: 2.9 or higher
- **Python**: 3.6 or higher
- **SSH Client**: OpenSSH or compatible

Install Ansible:
```bash
# Ubuntu/Debian
sudo apt update && sudo apt install ansible -y

# macOS
brew install ansible

# pip
pip3 install ansible
```

### Target Nodes

- **OS**: Ubuntu 18.04+, Debian 10+, RHEL/CentOS 7+, Rocky Linux 8+
- **RAM**: 2GB minimum (4GB+ for masters)
- **CPU**: 2 cores minimum (4+ for masters)
- **Disk**: 20GB+ available
- **Python**: 3.6+
- **Privileges**: Passwordless sudo access
- **SSH**: Key-based authentication configured

### Network Ports

| Port | Purpose |
|------|---------|
| 22 | SSH |
| 6443 | Kubernetes API |
| 9345 | RKE2 Supervisor API |
| 10250 | Kubelet metrics |
| 2379-2380 | etcd (masters only) |

### SSH Key Setup

```bash
# Generate SSH key
ssh-keygen -t ed25519 -C "your_email@example.com"

# Copy to each target node
ssh-copy-id user@node-ip

# Test connection
ssh user@node-ip "echo 'Connection successful'"
```

## Usage

### Setup New Cluster

Run the manager and follow the prompts:

```bash
./rke2-manager.py
```

Select option 1, then provide:
1. Number of master nodes (minimum 1, recommend 3 for HA)
2. Number of worker nodes (0 or more)
3. IP addresses for each node
4. SSH username
5. SSH private key path
6. Python interpreter path

The script will:
- Validate all inputs
- Generate inventory file at `inventory/hosts.yml`
- Display configuration summary
- Run the Ansible playbook
- Show access instructions

### Add Nodes to Existing Cluster

```bash
./rke2-manager.py
```

Select option 2, then:
1. Choose master or worker nodes
2. Specify number of nodes to add
3. Provide IP addresses
4. Confirm and deploy

The script automatically:
- Backs up current inventory
- Updates inventory with new nodes
- Runs the add-nodes playbook with `--limit` flag
- Offers rollback if playbook fails

### Manual Playbook Execution

```bash
# Check connectivity
ansible -i inventory/hosts.yml all -m ping

# Install new cluster
ansible-playbook -i inventory/hosts.yml playbooks/rke2-install.yml

# Add specific nodes
ansible-playbook -i inventory/hosts.yml playbooks/rke2-add-nodes.yml --limit worker03,worker04

# Verbose mode
ansible-playbook -i inventory/hosts.yml playbooks/rke2-install.yml -vvv
```

## Accessing Your Cluster

### On Master Node

```bash
ssh user@master-ip
export KUBECONFIG=/etc/rancher/rke2/rke2.yaml
/var/lib/rancher/rke2/bin/kubectl get nodes
```

### From Control Machine

```bash
# Copy kubeconfig
scp -i ~/.ssh/id_rsa user@master-ip:/etc/rancher/rke2/rke2.yaml ~/.kube/rke2-config

# Update server IP (macOS)
sed -i '' 's/127.0.0.1/MASTER_IP/g' ~/.kube/rke2-config

# Update server IP (Linux)
sed -i 's/127.0.0.1/MASTER_IP/g' ~/.kube/rke2-config

# Use the config
export KUBECONFIG=~/.kube/rke2-config
kubectl get nodes
```

## Architecture

### Deployment Flow

1. **Primary Master**: Installed first, creates cluster and generates join token
2. **Additional Masters**: Join using token for HA control plane
3. **Worker Nodes**: Join as agents to run workloads

### Token Mechanism

- Primary master generates token at `/var/lib/rancher/rke2/server/node-token`
- Token and server URL shared via Ansible facts
- All additional nodes use this token to join the cluster

### Services

- **Masters**: Run `rke2-server.service` with embedded etcd
- **Workers**: Run `rke2-agent.service` for workload execution

## Configuration

### Inventory File

Generated at `inventory/hosts.yml`:

```yaml
all:
  vars:
    ansible_python_interpreter: /usr/bin/python3
    ansible_user: username
    ansible_ssh_private_key_file: /path/to/key
  children:
    masters:
      hosts:
        master01:
          ansible_host: 192.168.1.10
    workers:
      hosts:
        worker01:
          ansible_host: 192.168.1.20
```

### Ansible Configuration

[ansible.cfg](ansible.cfg) sets defaults:
- Disables SSH host key checking
- Enables privilege escalation via sudo
- Uses passwordless sudo (must be configured on target nodes)

### RKE2 Configuration

Written to `/etc/rancher/rke2/config.yaml` on each node:

**Primary Master:**
```yaml
write-kubeconfig-mode: "0644"
node-name: "master01"
```

**Additional Masters:**
```yaml
server: "https://PRIMARY_MASTER_IP:9345"
token: "CLUSTER_TOKEN"
write-kubeconfig-mode: "0644"
node-name: "master02"
```

**Workers:**
```yaml
server: "https://PRIMARY_MASTER_IP:9345"
token: "CLUSTER_TOKEN"
node-name: "worker01"
```

## Troubleshooting

### Check Service Status

```bash
# On masters
sudo systemctl status rke2-server
sudo journalctl -u rke2-server -f

# On workers
sudo systemctl status rke2-agent
sudo journalctl -u rke2-agent -f
```

### Verify Cluster Health

```bash
kubectl get nodes -o wide
kubectl get pods -n kube-system
ansible -i inventory/hosts.yml all -m shell -a "systemctl status rke2-*"
```

### Common Issues

**SSH connection refused**
```bash
# Check SSH service
systemctl status sshd

# Verify firewall
sudo ufw status
sudo ufw allow 22/tcp
```

**Token not found**
- Ensure primary master installation completed successfully
- Check `journalctl -u rke2-server` for errors

**Port 9345 connection refused**
```bash
# Open required port
sudo ufw allow 9345/tcp
# or
sudo firewall-cmd --permanent --add-port=9345/tcp
sudo firewall-cmd --reload
```

**Swap is enabled**
```bash
# Playbooks handle this automatically, but if needed:
sudo swapoff -a
sudo sed -i '/ swap / s/^/#/' /etc/fstab
```

## Advanced Usage

### Custom RKE2 Configuration

Edit `playbooks/rke2-install.yml` to add custom settings:

```yaml
- name: Write RKE2 server config
  copy:
    dest: /etc/rancher/rke2/config.yaml
    content: |
      write-kubeconfig-mode: "0644"
      node-name: "{{ inventory_hostname }}"
      tls-san:
        - "kubernetes.example.com"
      cluster-cidr: "10.42.0.0/16"
      service-cidr: "10.43.0.0/16"
```

### Node Labels

```yaml
node-label:
  - "environment=production"
  - "node-type=gpu"
```

### Master Taints

```bash
kubectl taint nodes master01 node-role.kubernetes.io/master=:NoSchedule
```

### Upgrade RKE2

```bash
# On each node
curl -sfL https://get.rke2.io | INSTALL_RKE2_VERSION=v1.28.5+rke2r1 sh -

# Restart services (masters first, one at a time)
sudo systemctl restart rke2-server  # or rke2-agent
```

### Backup etcd

```bash
# On master node
/var/lib/rancher/rke2/bin/rke2 etcd-snapshot save --name backup-$(date +%Y%m%d)

# Snapshots stored in:
/var/lib/rancher/rke2/server/db/snapshots/
```

## Project Structure

```
.
├── rke2-manager.py              # Primary tool for cluster management
├── playbooks/
│   ├── rke2-install.yml         # Initial cluster installation
│   └── rke2-add-nodes.yml       # Add nodes to existing cluster
├── inventory/
│   ├── hosts.yml                # Generated inventory (gitignored)
│   └── hosts.yml.example        # Example template
└── ansible.cfg                  # Ansible configuration
```

## Security Best Practices

- Use strong SSH keys (Ed25519 or RSA 4096-bit)
- Protect private keys with `chmod 600`
- Use different keys for different environments
- Configure passwordless sudo with specific commands only:
  ```bash
  username ALL=(ALL) NOPASSWD: /usr/bin/systemctl, /usr/bin/apt-get
  ```
- Restrict firewall to essential ports only
- Implement Kubernetes Network Policies
- Keep nodes and RKE2 updated regularly

## FAQ

**Q: How many master nodes should I use?**

- Development: 1 master
- Production: 3 masters (tolerates 1 failure)
- Critical: 5 masters (tolerates 2 failures)

**Q: Can I use this on cloud providers?**

Yes. Ensure security groups allow required ports and use private IPs for cluster communication.

**Q: How do I uninstall RKE2?**

```bash
# On masters
sudo /usr/local/bin/rke2-uninstall.sh

# On workers
sudo /usr/local/bin/rke2-agent-uninstall.sh
```

**Q: Is this production-ready?**

Yes, but ensure you:
- Use multi-master HA setup
- Implement proper backups
- Set up monitoring
- Test in staging first

## Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Test thoroughly on multiple OS distributions
4. Submit a pull request

## Resources

- [RKE2 Documentation](https://docs.rke2.io/)
- [Ansible Documentation](https://docs.ansible.com/)
- [Kubernetes Documentation](https://kubernetes.io/docs/)

## License

See repository for license information.
# rke2-ansible-installation
