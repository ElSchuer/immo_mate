import logging
import logging.handlers
import os
from datetime import datetime
import sys

def setup_logging(log_level=logging.INFO, log_to_file=True, log_to_console=True):
    """
    Set up comprehensive logging for ImmoMate
    
    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_to_file: Whether to log to files
        log_to_console: Whether to log to console
    """
    
    # Create logs directory if it doesn't exist
    logs_dir = "logs"
    if not os.path.exists(logs_dir):
        os.makedirs(logs_dir)
    
    # Create formatters
    detailed_formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(name)-20s | %(funcName)-20s | %(lineno)-4d | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    simple_formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(message)s',
        datefmt='%H:%M:%S'
    )
    
    # Get root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    
    # Clear existing handlers
    root_logger.handlers.clear()
    
    if log_to_file:
        # Main application log (rotating)
        main_log_file = os.path.join(logs_dir, 'immomate.log')
        main_handler = logging.handlers.RotatingFileHandler(
            main_log_file, 
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5,
            encoding='utf-8'
        )
        main_handler.setLevel(log_level)
        main_handler.setFormatter(detailed_formatter)
        root_logger.addHandler(main_handler)
        
        # Error-only log
        error_log_file = os.path.join(logs_dir, 'errors.log')
        error_handler = logging.handlers.RotatingFileHandler(
            error_log_file,
            maxBytes=5*1024*1024,  # 5MB
            backupCount=3,
            encoding='utf-8'
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(detailed_formatter)
        root_logger.addHandler(error_handler)
        
        # Daily log file
        today = datetime.now().strftime('%Y-%m-%d')
        daily_log_file = os.path.join(logs_dir, f'daily_{today}.log')
        daily_handler = logging.FileHandler(daily_log_file, encoding='utf-8')
        daily_handler.setLevel(log_level)
        daily_handler.setFormatter(detailed_formatter)
        root_logger.addHandler(daily_handler)
    
    if log_to_console:
        # Console handler (simpler format)
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)  # Only INFO and above to console
        console_handler.setFormatter(simple_formatter)
        root_logger.addHandler(console_handler)
    
    # Create specialized loggers
    
    # Web interface logger
    web_logger = logging.getLogger('web_interface')
    if log_to_file:
        web_log_file = os.path.join(logs_dir, 'web_interface.log')
        web_handler = logging.handlers.RotatingFileHandler(
            web_log_file,
            maxBytes=5*1024*1024,
            backupCount=3,
            encoding='utf-8'
        )
        web_handler.setLevel(log_level)
        web_handler.setFormatter(detailed_formatter)
        web_logger.addHandler(web_handler)
    
    # Scraping/monitoring logger
    scraping_logger = logging.getLogger('scraping')
    if log_to_file:
        scraping_log_file = os.path.join(logs_dir, 'scraping.log')
        scraping_handler = logging.handlers.RotatingFileHandler(
            scraping_log_file,
            maxBytes=10*1024*1024,
            backupCount=5,
            encoding='utf-8'
        )
        scraping_handler.setLevel(log_level)
        scraping_handler.setFormatter(detailed_formatter)
        scraping_logger.addHandler(scraping_handler)
    
    # Telegram logger
    telegram_logger = logging.getLogger('telegram')
    if log_to_file:
        telegram_log_file = os.path.join(logs_dir, 'telegram.log')
        telegram_handler = logging.handlers.RotatingFileHandler(
            telegram_log_file,
            maxBytes=2*1024*1024,
            backupCount=3,
            encoding='utf-8'
        )
        telegram_handler.setLevel(log_level)
        telegram_handler.setFormatter(detailed_formatter)
        telegram_logger.addHandler(telegram_handler)
    
    # Application performance logger
    perf_logger = logging.getLogger('performance')
    if log_to_file:
        perf_log_file = os.path.join(logs_dir, 'performance.log')
        perf_handler = logging.handlers.RotatingFileHandler(
            perf_log_file,
            maxBytes=5*1024*1024,
            backupCount=3,
            encoding='utf-8'
        )
        perf_handler.setLevel(log_level)
        perf_handler.setFormatter(detailed_formatter)
        perf_logger.addHandler(perf_handler)
    
    # Log startup message
    logging.info("=" * 80)
    logging.info("ImmoMate Logging System Initialized")
    logging.info(f"Log Level: {logging.getLevelName(log_level)}")
    logging.info(f"Logs Directory: {os.path.abspath(logs_dir)}")
    logging.info(f"File Logging: {'Enabled' if log_to_file else 'Disabled'}")
    logging.info(f"Console Logging: {'Enabled' if log_to_console else 'Disabled'}")
    logging.info("=" * 80)

def get_logger(name):
    """Get a logger with the specified name"""
    return logging.getLogger(name)

def log_function_call(func_name, *args, **kwargs):
    """Helper to log function calls with parameters"""
    logger = logging.getLogger('function_calls')
    args_str = ', '.join([str(arg) for arg in args])
    kwargs_str = ', '.join([f"{k}={v}" for k, v in kwargs.items()])
    params = ', '.join(filter(None, [args_str, kwargs_str]))
    logger.debug(f"CALL: {func_name}({params})")

def log_performance(operation, duration, details=None):
    """Log performance metrics"""
    perf_logger = logging.getLogger('performance')
    details_str = f" | {details}" if details else ""
    perf_logger.info(f"PERF: {operation} took {duration:.2f}s{details_str}")

def log_error_with_context(error, context=None, extra_data=None):
    """Log errors with additional context"""
    logger = logging.getLogger('errors')
    context_str = f" | Context: {context}" if context else ""
    extra_str = f" | Extra: {extra_data}" if extra_data else ""
    logger.error(f"ERROR: {str(error)}{context_str}{extra_str}", exc_info=True)

# Decorator for automatic function logging
def logged(logger_name=None):
    """Decorator to automatically log function calls and errors"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            logger = logging.getLogger(logger_name or func.__module__)
            logger.debug(f"Entering {func.__name__}")
            try:
                result = func(*args, **kwargs)
                logger.debug(f"Exiting {func.__name__} successfully")
                return result
            except Exception as e:
                logger.error(f"Error in {func.__name__}: {str(e)}", exc_info=True)
                raise
        return wrapper
    return decorator
