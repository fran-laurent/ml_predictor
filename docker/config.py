import yaml

class DockerDeploySetting:
    """
    Holds configuration for Docker image creation, push, and run container.
    Parameters are loaded from the YAML config file.
    """
    def __init__(self, setting_file_path):
        with open(setting_file_path, 'r') as f:
            setting_params = yaml.safe_load(f)
            
        params = setting_params.get('job_params', {})

        self.BUILD_BASE_IMAGE = params.get('BUILD_BASE_IMAGE', False)
        self.BUILD_APP_IMAGE = params.get('BUILD_APP_IMAGE', True)

        self.REMOVE_IMAGE_BEFORE_BUILD = params.get('REMOVE_IMAGE_BEFORE_BUILD', True)

        self.BASE_DOCKER_IMAGE_NAME = params.get('BASE_DOCKER_IMAGE_NAME', 'sl_baseos:latest')
        self.APP_DOCKER_IMAGE_NAME = params.get('APP_DOCKER_IMAGE_NAME', 'ghcr.io/deepranalytics/supervised_learning:latest')
        
        self.LOG_FILE = params.get('LOG_FILE', './docker/logs/build_docker.log')
        self.LOG_LEVEL = params.get('LOG_LEVEL', 'INFO')

        self.BASE_DOCKERFILE_PATH = params.get('BASE_DOCKERFILE_PATH', './docker/baseos/Dockerfile')
        self.APP_DOCKERFILE_PATH = params.get('APP_DOCKERFILE_PATH', './docker/Dockerfile')
        
        self.PUSH_IMAGE = params.get('PUSH_IMAGE', False)

        self.RUN_IMAGE = params.get('RUN_IMAGE', False)
        # If true, run the image with its default CMD; if false, open an interactive bash shell
        self.RUN_USE_IMAGE_CMD = params.get('RUN_USE_IMAGE_CMD', False)
