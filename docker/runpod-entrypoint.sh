#!/bin/bash

set -e

# Check for the PUBLIC_KEY environment variable provided by RunPod
if [ -n "$PUBLIC_KEY" ]; then
    echo "Found PUBLIC_KEY, injecting into authorized_keys..."
    mkdir -p /root/.ssh
    # Add the key(s) to the authorized_keys file
    echo -e "$PUBLIC_KEY" >> /root/.ssh/authorized_keys
    
    # Set correct permissions
    chmod 700 /root/.ssh
    chmod 600 /root/.ssh/authorized_keys
    echo "SSH key(s) injected successfully."
else
    echo "WARNING: No PUBLIC_KEY environment variable found."
fi

# Start the SSH daemon in the foreground
echo "Starting SSH daemon..."
exec /usr/sbin/sshd -D -e
