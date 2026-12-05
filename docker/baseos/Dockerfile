FROM registry.access.redhat.com/ubi8/ubi:latest

USER root

RUN yum -y update && \ 
    yum -y install python3.11 python3.11-pip git && \
    pip3 install --upgrade pip && \
    yum clean all && \
    rm -rf /root/.cache/pip

COPY requirements.txt /root/

RUN pip install -r /root/requirements.txt && \
    rm -rf /root/.cache/pip

# Install essential CLI tools: GitHub CLI and AWS CLI
RUN dnf config-manager --add-repo https://cli.github.com/packages/rpm/gh-cli.repo && \
    yum install -y gh unzip && \
    curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip" && \
    unzip awscliv2.zip && \
    ./aws/install && \
    rm -rf awscliv2.zip aws && \
    yum clean all

RUN yum -y install openssh-server openssh-clients && \
    yum clean all && \
    mkdir -p /var/run/sshd && \
    ssh-keygen -A && \
    # Explicitly configure SSHD for key-based auth
    echo "PermitRootLogin yes" >> /etc/ssh/sshd_config && \
    echo "PubkeyAuthentication yes" >> /etc/ssh/sshd_config && \
    echo "PasswordAuthentication no" >> /etc/ssh/sshd_config && \
    # Set up the authorized_keys file and permissions
    mkdir -p /root/.ssh && touch /root/.ssh/authorized_keys && \
    chmod 700 /root/.ssh && chmod 600 /root/.ssh/authorized_keys