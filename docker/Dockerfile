FROM sl_baseos

USER root

COPY docker/runpod-entrypoint.sh /usr/local/bin/runpod-entrypoint.sh
RUN chmod +x /usr/local/bin/runpod-entrypoint.sh

# Now, copy the rest of the application code
COPY . /root/SupervisedLearning
RUN pip install --no-cache-dir -e /root/SupervisedLearning/AlphaStorageManager

# COPY . /workspace/SupervisedLearning
# RUN pip install --no-cache-dir -e /workspace/SupervisedLearning/AlphaStorageManager

ENTRYPOINT ["/usr/local/bin/runpod-entrypoint.sh"]