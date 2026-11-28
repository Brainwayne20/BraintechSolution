from datetime import datetime, timezone, timedelta
import os
import qrcode
from sqlalchemy import or_
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import (
    LoginManager,
    login_user,
    login_required,
    logout_user,
    current_user
)
from flask_wtf.csrf import CSRFProtect

db = SQLAlchemy()
migrate = Migrate()

login_manager = LoginManager()
login_manager.login_view = "admin_login"
login_manager.login_message_category = "warning"

csrf = CSRFProtect()


def create_app():
    app = Flask(__name__)

    # Load application configuration
    app.config.from_object("config.Config")

    app.config["QR_CODE_FOLDER"] = os.path.join(
    app.static_folder, "qr_codes"
)

    os.makedirs(app.config["QR_CODE_FOLDER"], exist_ok=True)

    # Initialize database
    db.init_app(app)
    migrate.init_app(app, db)

    # Initialize authentication and security
    login_manager.init_app(app)
    csrf.init_app(app)

    # Register database models
    from app.models import ContactMessage, Admin, QRCode, QRScan

    # Load authenticated administrator
    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(Admin, int(user_id))

    # Homepage
    @app.route("/")
    def home():
        return render_template("index.html")

    # Administrator login
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")

            admin = Admin.query.filter_by(username=username).first()

            if admin and admin.check_password(password):
                login_user(admin)
                return redirect(url_for("admin_dashboard"))

            flash("Invalid username or password.", "error")

        return render_template("admin/login.html")

    
  
    @app.route("/admin/dashboard")
    @login_required
    def admin_dashboard():
        page = request.args.get("page", 1, type=int)
        status = request.args.get("status", "all")
        search = request.args.get("search", "").strip()
        status = request.args.get("status", "all")

        query = ContactMessage.query

        # Filter enquiries by their read status
        if status == "unread":
            query = query.filter_by(is_read=False)

        elif status == "read":
            query = query.filter_by(is_read=True)

        if search:
            query = query.filter(
        or_(
            ContactMessage.name.ilike(f"%{search}%"),
            ContactMessage.email.ilike(f"%{search}%"),
            ContactMessage.subject.ilike(f"%{search}%")
        )
    )

        # Display newest enquiries first
        messages = query.order_by(
            ContactMessage.created_at.desc()
        ).paginate(
            page=page,
            per_page=10,
            error_out=False
        )

        # Dashboard statistics
        total_messages = ContactMessage.query.count()

        unread_messages = ContactMessage.query.filter_by(
            is_read=False
        ).count()

        return render_template(
            "admin/dashboard.html",
            messages=messages,
            total_messages=total_messages,
            unread_messages=unread_messages,
            status=status,
            search=search
        )



    
    # View an individual enquiry
    @app.route("/admin/message/<int:message_id>")
    @login_required
    def admin_message_detail(message_id):
        message = db.get_or_404(ContactMessage, message_id)

        # Automatically mark the enquiry as read
        message.is_read = True
        db.session.commit()

        return render_template(
            "admin/message_detail.html",
            message=message
        )

    
    # Bulk actions for enquiries
    @app.route("/admin/messages/bulk-action", methods=["POST"])
    @login_required
    def admin_bulk_action():
        selected_ids = request.form.getlist("message_ids")
        action = request.form.get("action")
        status = request.form.get("status", "all")

        if status not in ["all", "read", "unread"]:
            status = "all"

        if not selected_ids:
            flash("Please select at least one enquiry.", "error")
            return redirect(url_for("admin_dashboard", status=status))

        try:
            message_ids = [int(message_id) for message_id in selected_ids]
        except ValueError:
            flash("Invalid enquiry selection.", "error")
            return redirect(url_for("admin_dashboard", status=status))

        selected_messages = ContactMessage.query.filter(
            ContactMessage.id.in_(message_ids)
        ).all()

        if action == "mark_read":
            for message in selected_messages:
                message.is_read = True

            db.session.commit()
            flash("Selected enquiries marked as read.", "success")

        elif action == "delete":
            for message in selected_messages:
                db.session.delete(message)

            db.session.commit()
            flash("Selected enquiries deleted successfully.", "success")

        else:
            flash("Invalid bulk action.", "error")

        return redirect(url_for("admin_dashboard", status=status))


    # Administrator logout
    @app.route("/admin/logout", methods=["POST"])
    @login_required
    def admin_logout():
        logout_user()
        flash("You have been logged out successfully.", "success")
        return redirect(url_for("admin_login"))

    
    # Delete an enquiry
    @app.route("/admin/message/<int:message_id>/delete", methods=["POST"])
    @login_required
    def admin_delete_message(message_id):
        message = db.get_or_404(ContactMessage, message_id)

        db.session.delete(message)
        db.session.commit()

        flash("Enquiry deleted successfully.", "success")

        return redirect(url_for("admin_dashboard"))


    # Public contact form
    @app.route("/contact", methods=["POST"])
    def contact():
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        subject = request.form.get("subject", "").strip()
        message = request.form.get("message", "").strip()

        if not all([name, email, subject, message]):
            return "Please complete all fields.", 400

        if "@" not in email or "." not in email.split("@")[-1]:
            return "Please enter a valid email address.", 400

        new_message = ContactMessage(
            name=name,
            email=email,
            subject=subject,
            message=message
        )

        db.session.add(new_message)
        db.session.commit()

        return """
        <h1>Thank You!</h1>
        <p>Your enquiry has been received successfully.</p>
        <p>Your message has been saved.</p>
        <a href="/">Return to Homepage</a>
        """
    
    # Dynamic QR Code Redirect
    @app.route("/q/<token>")
    def dynamic_qr_redirect(token):
        qr = QRCode.query.filter_by(token=token).first_or_404()

        if not qr.is_active:
            return "This QR code has been deactivated.", 403

        qr.scan_count += 1

        user_agent = request.user_agent.string
        user_agent_lower = user_agent.lower()

        if "ipad" in user_agent_lower or "tablet" in user_agent_lower:
            device_type = "Tablet"
        elif any(device in user_agent_lower for device in ["mobile", "iphone", "android"]):
            device_type = "Mobile"
        else:
            device_type = "Desktop"

        browser = request.user_agent.browser or "Unknown"

        scan = QRScan(
            qr_id=qr.id,
            ip_address=request.remote_addr,
            device_type=device_type,
            browser=browser
        )

        db.session.add(scan)
        db.session.commit()

        return redirect(qr.content)

        
    # QR Code Management Page
    @app.route("/admin/qr-codes")
    @login_required
    def qr_code_management():
        search = request.args.get("search", "").strip()
        status = request.args.get("status", "all")
        query = QRCode.query

        if search:
            query = query.filter(
                QRCode.name.ilike(f"%{search}%")
                
            )

        if status == "active":
            query = query.filter_by(is_active=True)
        elif status == "inactive":
             query = query.filter_by(is_active=False)

        qr_codes = query.order_by(
            QRCode.created_at.desc()
        ).all()

        top_qr_codes = QRCode.query.order_by(
            QRCode.scan_count.desc()
        ).limit(5).all()

        total_qr_codes = QRCode.query.count()

        total_scans = db.session.query(
            db.func.sum(QRCode.scan_count)
        ).scalar() or 0

        active_qr_codes = QRCode.query.filter_by(
            is_active=True
        ).count()

        inactive_qr_codes = QRCode.query.filter_by(
            is_active=False
        ).count()

        return render_template(
            "admin/qr_codes.html",
            qr_codes=qr_codes,
            top_qr_codes=top_qr_codes,
            total_qr_codes=total_qr_codes,
            total_scans=total_scans,
            active_qr_codes=active_qr_codes,
            inactive_qr_codes=inactive_qr_codes,
            search=search,
            status=status
        )


        
    # QR Code Generator
    @app.route("/admin/qr-codes/generate", methods=["POST"])
    @login_required
    def generate_qr():
        name = request.form.get("name", "").strip()
        content = request.form.get("content", "").strip()

        if not name or not content:
            flash("Please complete all fields.", "error")
            return redirect(url_for("qr_code_management"))

        if not content.startswith(("https://", "http://")):
            flash("Please enter a valid website URL beginning with http:// or https://.", "error")
            return redirect(url_for("qr_code_management"))

        filename = f"qr_{__import__('uuid').uuid4().hex}.png"
        token = __import__('uuid').uuid4().hex

        new_qr = QRCode(
            name=name,
            content=content,
            filename=filename,
            token=token
        )

        db.session.add(new_qr)

        dynamic_url = url_for(
            "dynamic_qr_redirect",
            token=token,
            _external=True
        )

        qr_image = qrcode.make(dynamic_url)

        filepath = os.path.join(
            app.config["QR_CODE_FOLDER"],
            filename
        )

        qr_image.save(filepath)

        db.session.commit()

        flash("Dynamic QR code generated successfully.", "success")

        return redirect(url_for("qr_code_management"))

    
   # Individual QR Code Analytics
    @app.route("/admin/qr-codes/<int:qr_id>/analytics")
    @login_required
    def qr_analytics(qr_id):
        from collections import Counter
        from datetime import timedelta

        qr = db.get_or_404(QRCode, qr_id)

        scans = QRScan.query.filter_by(
            qr_id=qr.id
        ).order_by(
        QRScan.scanned_at.desc()
        ).all()

        device_counts = Counter(
            scan.device_type or "Unknown" for scan in scans
        )

        today = datetime.now(timezone.utc).date()
        dates = [
            today - timedelta(days=i)
            for i in range(6, -1, -1)
        ]

        daily_counts = Counter(
        scan.scanned_at.date()
        for scan in scans
        if scan.scanned_at
    )

        date_labels = [day.strftime("%d %b") for day in dates]
        date_counts = [daily_counts[day] for day in dates]

        return render_template(
            "admin/qr_analytics.html",
            qr=qr,
            scans=scans,
            device_labels=list(device_counts.keys()),
            device_counts=list(device_counts.values()),
            date_labels=date_labels,
            date_counts=date_counts
        )
        
    # Edit QR Code
    @app.route("/admin/qr-codes/<int:qr_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_qr(qr_id):
        qr = db.get_or_404(QRCode, qr_id)

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            content = request.form.get("content", "").strip()

            if not name or not content:
                flash("Please complete all fields.", "error")
                return redirect(url_for("edit_qr", qr_id=qr.id))

            if not content.startswith(("https://", "http://")):
                flash("Please enter a valid website URL.", "error")
                return redirect(url_for("edit_qr", qr_id=qr.id))

            qr.name = name
            qr.content = content

            db.session.commit()

            flash("Dynamic QR code updated successfully.", "success")
            return redirect(url_for("qr_code_management"))

        return render_template("admin/edit_qr.html", qr=qr)

        
    # Activate or Deactivate QR Code
    @app.route("/admin/qr-codes/<int:qr_id>/toggle", methods=["POST"])
    @login_required
    def toggle_qr_status(qr_id):
        qr = db.get_or_404(QRCode, qr_id)

        qr.is_active = not qr.is_active
        db.session.commit()

        if qr.is_active:
            flash("QR code activated successfully.", "success")
        else:
            flash("QR code deactivated successfully.", "success")

        return redirect(url_for("qr_code_management"))


        # Delete QR Code
    @app.route("/admin/qr-codes/<int:qr_id>/delete", methods=["POST"])
    @login_required
    def delete_qr(qr_id):
        qr = db.get_or_404(QRCode, qr_id)

        filepath = os.path.join(
            app.config["QR_CODE_FOLDER"],
            qr.filename
        )

        if os.path.exists(filepath):
            os.remove(filepath)

        db.session.delete(qr)
        db.session.commit()

        flash("QR code deleted successfully.", "success")

        return redirect(url_for("qr_code_management"))
    
    return app
