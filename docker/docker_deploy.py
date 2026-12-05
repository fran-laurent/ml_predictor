import logging
import subprocess
import argparse
import time
import os
from ml_predictor.config import DockerDeploySetting

# Class to handle building and deploying Docker images for the project
class DockerDeployer:
    """
    Handles building, pushing, and optionally running Docker images for the project.
    Uses configuration from ContainerDeploymentSetting.
    """
    def __init__(self, config: DockerDeploySetting):
        """
        Store the config object (DockerDeploySetting) for use in build/push/run steps.
        """
        # Store the config object (DockerDeploySetting)
        self.config = config

    def execute(self, command):
        """
        Run a shell command and yield output lines. Raises error if command fails.
        """
        # Helper to run a shell command and yield output lines
        popen = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        for stdout_line in iter(popen.stdout.readline, ""):
            yield stdout_line
        popen.stdout.close()
        return_code = popen.wait()
        if return_code:
            raise subprocess.CalledProcessError(return_code, command)

    def deploy(self):
        """
        Optionally remove, rebuild, push, and run Docker images as per config flags.
        """
        # Optionally remove and rebuild the base Docker image
        if getattr(self.config, 'BUILD_BASE_IMAGE', False):
            t_base = time.time()
            if getattr(self.config, 'REMOVE_IMAGE_BEFORE_BUILD', False):
                try:
                    for consoleOutput in self.execute(["docker", "rmi", "-f", self.config.BASE_DOCKER_IMAGE_NAME]):
                        logging.info(consoleOutput)
                except subprocess.CalledProcessError:
                    logging.warning(f"Base image {self.config.BASE_DOCKER_IMAGE_NAME} not present; skipping removal.")
            
            for consoleOutput in self.execute([
                "docker", "build", "--no-cache", "-t", self.config.BASE_DOCKER_IMAGE_NAME,
                "-f", self.config.BASE_DOCKERFILE_PATH, "."
            ]):
                logging.info(consoleOutput)
            elapsed_base = time.time() - t_base
            print(f"[deploy] BUILD_BASE_IMAGE duration: {elapsed_base:.2f} seconds")

        # Optionally remove and rebuild the app Docker image
        if getattr(self.config, 'BUILD_APP_IMAGE', False):
            t_app = time.time()
            if getattr(self.config, 'REMOVE_IMAGE_BEFORE_BUILD', False):
                try:
                    for consoleOutput in self.execute(["docker", "rmi", "-f", self.config.APP_DOCKER_IMAGE_NAME]):
                        logging.info(consoleOutput)
                except subprocess.CalledProcessError:
                    logging.warning(f"App image {self.config.APP_DOCKER_IMAGE_NAME} not present; skipping removal.")

            for consoleOutput in self.execute([
                "docker", "build", "--no-cache", "-t", self.config.APP_DOCKER_IMAGE_NAME,
                "-f", self.config.APP_DOCKERFILE_PATH, "."
            ]):
                logging.info(consoleOutput)
            elapsed_app = time.time() - t_app
            print(f"[deploy] BUILD_APP_IMAGE duration: {elapsed_app:.2f} seconds")

        # Optionally push the Docker image to a registry
        if getattr(self.config, 'PUSH_IMAGE', False):
            for consoleOutput in self.execute([
                "docker", "push", self.config.APP_DOCKER_IMAGE_NAME
            ]):
                logging.info(consoleOutput)

        # Optionally run the Docker image for testing
        if getattr(self.config, 'RUN_IMAGE', False):
            # Always attempt to mount host AWS credentials for local docker runs
            volume_flags = []
            host_aws_dir = os.path.expanduser("~/.aws")
            if os.path.isdir(host_aws_dir):
                volume_flags += ["-v", f"{host_aws_dir}:/root/.aws:ro"]
            else:
                logging.warning("~/.aws not found on host; proceeding without AWS credentials mount. S3 download may fail if the container lacks credentials.")

            if getattr(self.config, 'RUN_USE_IMAGE_CMD', False):
                # Use the image's default CMD
                run_cmd = ["docker", "run", "--rm", *volume_flags, self.config.APP_DOCKER_IMAGE_NAME]
            else:
                # Open interactive bash shell with optional envs
                run_cmd = [
                    "docker", "run", "--rm", "-it", *volume_flags, "--entrypoint", "bash", self.config.APP_DOCKER_IMAGE_NAME
                ]
            for consoleOutput in self.execute(run_cmd):
                logging.info(consoleOutput)


if __name__ == '__main__':
    # Parse command-line arguments for config file location
    parser = argparse.ArgumentParser(description='Build and deploy Docker images for the project.')
    parser.add_argument('--config', type=str, default='config/docker_image_deploy_settings.yaml', help='Path to the YAML config file.')
    args = parser.parse_args()

    # Load cluster workflow settings from YAML config
    settings = DockerDeploySetting(args.config)

    # Set up logging using config values
    logging.basicConfig(
        level=getattr(logging, settings.LOG_LEVEL),
        format='%(asctime)s - %(filename)s - %(lineno)d - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(settings.LOG_FILE, mode='w')
        ]
    )
    logging.info(f"Logging the info in {settings.LOG_FILE}")

    # Create and run the deployer
    deployer = DockerDeployer(settings)
    deployer.deploy()