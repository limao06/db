"""Blueprint registration."""

from .analysis_routes import bp as analysis_bp
from .config_routes import bp as config_bp
from .file_routes import bp as files_bp
from .label_routes import bp as label_bp
from .page_routes import bp as pages_bp
from .postgres_routes import bp as postgres_bp


def register_blueprints(app):
    app.register_blueprint(pages_bp)
    app.register_blueprint(config_bp)
    app.register_blueprint(files_bp)
    app.register_blueprint(label_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(postgres_bp)
