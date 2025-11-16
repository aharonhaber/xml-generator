"""
XML Generator from XSD Schema
A Streamlit application for creating XML files from XSD schemas with template management.
Supports nested XML structures with clear path visualization.
"""

import streamlit as st
import os
import json
from pathlib import Path
from lxml import etree
from typing import Dict, List, Any, Optional
import xml.etree.ElementTree as ET
from datetime import datetime

# Directory setup
XSD_DIR = "xsds"
TEMPLATE_DIR = "templates"

# Ensure directories exist
Path(XSD_DIR).mkdir(exist_ok=True)
Path(TEMPLATE_DIR).mkdir(exist_ok=True)


class XSDParser:
    """Parse XSD files and extract field information with full paths."""
    
    def __init__(self, xsd_path: str):
        self.xsd_path = xsd_path
        self.tree = etree.parse(xsd_path)
        self.root = self.tree.getroot()
        self.namespaces = {
            'xs': 'http://www.w3.org/2001/XMLSchema',
            'xsd': 'http://www.w3.org/2001/XMLSchema'
        }
    
    def get_elements(self) -> List[Dict[str, Any]]:
        """Extract all elements from the XSD schema with their full paths."""
        elements = []
        root_elem = self.get_root_element()
        
        # Find the root element definition
        root_elements = self.root.xpath(
            f'//xs:element[@name="{root_elem}"] | //xsd:element[@name="{root_elem}"]',
            namespaces=self.namespaces
        )
        
        if root_elements:
            # Recursively extract elements from the root
            self._extract_elements_recursive(root_elements[0], '', elements)
        
        # Also check for standalone element definitions
        for element in self.root.xpath('//xs:element[@name] | //xsd:element[@name]', 
                                      namespaces=self.namespaces):
            name = element.get('name')
            if name and name != root_elem:
                path = name
                elem_type = element.get('type', 'xs:string')
                
                # Check if this element is already in our list
                if not any(e['path'] == path for e in elements):
                    elements.append({
                        'name': name,
                        'type': self._simplify_type(elem_type),
                        'path': path,
                        'required': element.get('minOccurs', '1') != '0'
                    })
        
        return elements
    
    def _extract_elements_recursive(self, element, parent_path: str, elements: List[Dict]):
        """Recursively extract elements from an XSD element definition."""
        name = element.get('name')
        elem_type = element.get('type')
        ref = element.get('ref')
        
        if ref:
            # Handle references
            name = ref.split(':')[-1]  # Remove namespace prefix if present
        
        if not name:
            return
        
        # Build the path
        current_path = f"{parent_path}/{name}" if parent_path else name
        
        # Check if this is a complex type (has child elements)
        complex_type = element.find('./xs:complexType', self.namespaces)
        if complex_type is None:
            complex_type = element.find('./xsd:complexType', self.namespaces)
        
        # If no inline complex type, check for type reference
        if complex_type is None and elem_type:
            # Try to find the complex type definition
            type_name = elem_type.split(':')[-1]  # Remove namespace prefix
            complex_type = self.root.xpath(
                f'//xs:complexType[@name="{type_name}"] | //xsd:complexType[@name="{type_name}"]',
                namespaces=self.namespaces
            )
            complex_type = complex_type[0] if complex_type else None
        
        if complex_type is not None:
            # This element has children - process them
            # Find all child elements in sequences
            for seq in complex_type.xpath('.//xs:sequence | .//xsd:sequence', 
                                        namespaces=self.namespaces):
                for child in seq.xpath('./xs:element | ./xsd:element', 
                                      namespaces=self.namespaces):
                    self._extract_elements_recursive(child, current_path, elements)
            
            # Find all child elements in choices
            for choice in complex_type.xpath('.//xs:choice | .//xsd:choice', 
                                           namespaces=self.namespaces):
                for child in choice.xpath('./xs:element | ./xsd:element', 
                                        namespaces=self.namespaces):
                    self._extract_elements_recursive(child, current_path, elements)
        else:
            # This is a leaf element - add it to the list
            simplified_type = self._simplify_type(elem_type if elem_type else 'xs:string')
            
            elements.append({
                'name': name,
                'type': simplified_type,
                'path': current_path,
                'required': element.get('minOccurs', '1') != '0'
            })
    
    def _simplify_type(self, xsd_type: str) -> str:
        """Simplify XSD type names."""
        if not xsd_type:
            return 'string'
        
        # Remove namespace prefix
        simple_type = xsd_type.split(':')[-1]
        
        # Map common XSD types to simpler names
        type_mapping = {
            'string': 'string',
            'integer': 'integer',
            'int': 'integer',
            'decimal': 'decimal',
            'boolean': 'boolean',
            'date': 'date',
            'dateTime': 'datetime',
            'time': 'time',
        }
        
        return type_mapping.get(simple_type, simple_type)
    
    def get_root_element(self) -> Optional[str]:
        """Get the root element name from the XSD."""
        # Look for the first top-level element that's not inside a complexType
        root_elements = self.root.xpath(
            '/xs:schema/xs:element[@name] | /xsd:schema/xsd:element[@name]',
            namespaces=self.namespaces
        )
        
        if root_elements:
            return root_elements[0].get('name')
        
        # Fallback: get any element
        all_elements = self.root.xpath('//xs:element[@name] | //xsd:element[@name]', 
                                      namespaces=self.namespaces)
        if all_elements:
            return all_elements[0].get('name')
        
        return None


class TemplateManager:
    """Manage template configurations with association to specific XSD files."""
    
    @staticmethod
    def get_template_path(xsd_name: str, template_name: str) -> str:
        """Get the file path for a template."""
        safe_xsd_name = xsd_name.replace('.xsd', '').replace(' ', '_')
        safe_template_name = template_name.replace(' ', '_')
        return os.path.join(TEMPLATE_DIR, f"{safe_xsd_name}_{safe_template_name}.json")
    
    @staticmethod
    def save_template(xsd_name: str, template_name: str, permanent_fields: Dict[str, Dict], 
                     variable_fields: Dict[str, Dict]) -> bool:
        """Save a template to disk."""
        try:
            template_data = {
                'xsd_file': xsd_name,
                'permanent_fields': permanent_fields,
                'variable_fields': variable_fields,
                'created_at': datetime.now().isoformat(),
                'updated_at': datetime.now().isoformat()
            }
            
            template_path = TemplateManager.get_template_path(xsd_name, template_name)
            with open(template_path, 'w') as f:
                json.dump(template_data, f, indent=2)
            return True
        except Exception as e:
            st.error(f"Error saving template: {str(e)}")
            return False
    
    @staticmethod
    def load_template(xsd_name: str, template_name: str) -> Optional[Dict[str, Any]]:
        """Load a template from disk."""
        try:
            template_path = TemplateManager.get_template_path(xsd_name, template_name)
            if os.path.exists(template_path):
                with open(template_path, 'r') as f:
                    return json.load(f)
            return None
        except Exception as e:
            st.error(f"Error loading template: {str(e)}")
            return None
    
    @staticmethod
    def list_templates(xsd_name: str) -> List[str]:
        """List all templates for a given XSD."""
        safe_xsd_name = xsd_name.replace('.xsd', '').replace(' ', '_')
        prefix = f"{safe_xsd_name}_"
        
        templates = []
        for filename in os.listdir(TEMPLATE_DIR):
            if filename.startswith(prefix) and filename.endswith('.json'):
                # Extract template name
                template_name = filename[len(prefix):-5].replace('_', ' ')
                templates.append(template_name)
        
        return sorted(templates)
    
    @staticmethod
    def delete_template(xsd_name: str, template_name: str) -> bool:
        """Delete a template."""
        try:
            template_path = TemplateManager.get_template_path(xsd_name, template_name)
            if os.path.exists(template_path):
                os.remove(template_path)
                return True
            return False
        except Exception as e:
            st.error(f"Error deleting template: {str(e)}")
            return False


class XMLGenerator:
    """Generate XML from templates and user input with support for nested structures."""
    
    def __init__(self, xsd_path: str):
        self.xsd_path = xsd_path
        self.parser = XSDParser(xsd_path)
    
    def generate_xml(self, template_data: Dict[str, Any], variable_values: Dict[str, str]) -> str:
        """Generate XML from template and variable values."""
        root_element_name = self.parser.get_root_element() or "root"
        
        # Create root element
        root = ET.Element(root_element_name)
        
        # Add permanent fields
        permanent_fields = template_data.get('permanent_fields', {})
        for field_path, field_info in permanent_fields.items():
            # Handle both old format (string value) and new format (dict with value)
            if isinstance(field_info, str):
                value = field_info
            else:
                value = field_info.get('value', '')
            self._add_element_by_path(root, field_path, value)
        
        # Add variable fields
        variable_fields = template_data.get('variable_fields', {})
        for field_path, field_info in variable_fields.items():
            if field_path in variable_values:
                self._add_element_by_path(root, field_path, variable_values[field_path])
        
        # Convert to pretty-printed string
        return self._prettify_xml(root)
    
    def _add_element_by_path(self, root: ET.Element, path: str, value: str):
        """
        Add an element to the XML tree based on its path.
        Path format: "Parent/Child/Grandchild" or just "Element"
        This method creates all intermediate elements as needed.
        """
        if not path:
            return
        
        # Split the path into parts
        parts = path.split('/')
        
        # Skip the first part if it matches the root element name
        if parts[0] == root.tag:
            parts = parts[1:]
        
        if not parts:
            return
        
        current = root
        
        # Navigate/create the path to the target element
        for i, part in enumerate(parts):
            # Check if this element already exists
            existing = current.find(part)
            
            if existing is not None:
                # Element exists, use it
                current = existing
            else:
                # Create new element
                new_elem = ET.SubElement(current, part)
                current = new_elem
        
        # Set the value on the final element
        if value is not None and value != '':
            current.text = str(value)
    
    def _prettify_xml(self, element: ET.Element) -> str:
        """Return a pretty-printed XML string with XML declaration."""
        rough_string = ET.tostring(element, encoding='unicode')
        try:
            # Use lxml for pretty printing
            parsed = etree.fromstring(rough_string)
            pretty_xml = etree.tostring(parsed, pretty_print=True, encoding='unicode')
            return '<?xml version="1.0" encoding="UTF-8"?>\n' + pretty_xml
        except:
            # Fallback to basic formatting
            return '<?xml version="1.0" encoding="UTF-8"?>\n' + rough_string


def main():
    """Main Streamlit application."""
    st.set_page_config(page_title="XML Generator from XSD", layout="wide")
    
    st.title("🔧 XML Generator from XSD")
    st.markdown("Create XML files from XSD schemas with customizable templates.")
    st.markdown("---")
    
    # Get list of XSD files
    xsd_files = [f for f in os.listdir(XSD_DIR) if f.endswith('.xsd')]
    
    if not xsd_files:
        st.warning(f"⚠️ No XSD files found in the '{XSD_DIR}' directory.")
        st.info(f"💡 **Tip:** Place your XSD schema files in the `{XSD_DIR}` folder.")
        st.code(f"mkdir {XSD_DIR}\n# Copy your .xsd files to the {XSD_DIR} directory")
        return
    
    # Sidebar for XSD selection and navigation
    st.sidebar.title("📂 Schema Selection")
    selected_xsd = st.sidebar.selectbox("Select XSD File", xsd_files)
    
    st.sidebar.markdown("---")
    st.sidebar.title("🧭 Navigation")
    page = st.sidebar.radio("Select Page", ["Create/Edit Template", "Generate XML"])
    
    if page == "Create/Edit Template":
        create_edit_template_page(selected_xsd)
    else:
        generate_xml_page(selected_xsd)


def create_edit_template_page(selected_xsd: str):
    """Page for creating or editing templates."""
    st.header("📝 Create/Edit Template")
    st.caption(f"Working with schema: **{selected_xsd}**")
    
    xsd_path = os.path.join(XSD_DIR, selected_xsd)
    
    # Template selection
    col1, col2 = st.columns([3, 1])
    with col1:
        existing_templates = TemplateManager.list_templates(selected_xsd)
        template_options = ["Create New Template"] + existing_templates
        selected_template = st.selectbox("Template", template_options)
    
    with col2:
        st.markdown("<br>", unsafe_allow_html=True)
        if selected_template != "Create New Template" and st.button("🗑️ Delete", use_container_width=True):
            if TemplateManager.delete_template(selected_xsd, selected_template):
                st.success(f"✅ Template '{selected_template}' deleted!")
                st.rerun()
    
    # Template name input
    if selected_template == "Create New Template":
        template_name = st.text_input("Template Name", placeholder="e.g., Book Publisher Template")
        template_data = {'permanent_fields': {}, 'variable_fields': {}}
    else:
        template_name = selected_template
        template_data = TemplateManager.load_template(selected_xsd, selected_template)
        if template_data is None:
            template_data = {'permanent_fields': {}, 'variable_fields': {}}
    
    if not template_name:
        st.info("👆 Please enter a template name to continue.")
        return
    
    # Parse XSD
    try:
        parser = XSDParser(xsd_path)
        available_elements = parser.get_elements()
    except Exception as e:
        st.error(f"❌ Error parsing XSD: {str(e)}")
        return
    
    if not available_elements:
        st.warning("⚠️ No elements found in the XSD schema.")
        return
    
    st.markdown("---")
    
    # Display available fields with their paths
    st.subheader("🔍 Available Fields from XSD")
    
    with st.expander("📋 View All Available Fields", expanded=False):
        st.markdown("*These are all the fields detected in the schema with their hierarchical paths:*")
        for elem in available_elements:
            st.text(f"📌 {elem['name']}")
            st.text(f"   Path: {elem['path']}")
            st.text(f"   Type: {elem['type']} | Required: {'Yes' if elem['required'] else 'No'}")
            st.markdown("")
    
    st.markdown("---")
    
    # Field configuration
    st.subheader("⚙️ Configure Template Fields")
    
    # Initialize session state for fields
    if 'permanent_fields' not in st.session_state:
        st.session_state.permanent_fields = template_data.get('permanent_fields', {}).copy()
    if 'variable_fields' not in st.session_state:
        st.session_state.variable_fields = template_data.get('variable_fields', {}).copy()
    
    # Add new field
    st.markdown("#### ➕ Add New Field")
    
    # Initialize session state for search if not exists
    if 'field_search_text' not in st.session_state:
        st.session_state.field_search_text = ''
    if 'selected_field_path' not in st.session_state:
        st.session_state.selected_field_path = None
    if 'tab_completion_index' not in st.session_state:
        st.session_state.tab_completion_index = 0
    
    col1, col2 = st.columns([3, 2])
    
    with col1:
        # Create display options showing both name and full path
        field_display_options = []
        field_elements_map = {}  # Map display string to element
        field_paths_map = {}  # Map path to element
        
        for elem in available_elements:
            # Show the field name prominently with the path
            display = f"{elem['name']}  →  {elem['path']}"
            field_display_options.append(display)
            field_elements_map[display] = elem
            field_paths_map[elem['path']] = elem
        
        # Text input for searching/filtering with instructions
        st.markdown("💡 **Tips:** Type to filter • Tab for auto-complete • Backspace to edit selection")
        
        search_text = st.text_input(
            "Search and Select Field",
            value=st.session_state.field_search_text,
            key="field_search_input_box",
            placeholder="Type to filter (e.g., 'City', 'Address/', 'Customer') - Press Tab to auto-complete",
            help="Type any part of field name or path. Press Tab to cycle through auto-complete suggestions. Backspace to edit and re-filter."
        )
        
        # Detect if search text changed (user is editing)
        search_changed = (search_text != st.session_state.field_search_text)
        
        # If user edited the text (including backspace), clear selection and reset tab index
        if search_changed:
            st.session_state.field_search_text = search_text
            st.session_state.selected_field_path = None
            st.session_state.tab_completion_index = 0
        
        # Filter options based on search text
        if search_text.strip():
            filtered_options = [opt for opt in field_display_options 
                              if search_text.lower() in opt.lower()]
            filtered_paths = [field_elements_map[opt]['path'] for opt in filtered_options]
        else:
            filtered_options = field_display_options
            filtered_paths = [field_elements_map[opt]['path'] for opt in filtered_options]
        
        # Check if Tab was pressed (implement tab completion suggestion)
        # Since Streamlit doesn't directly support Tab key detection, we'll use a button
        if filtered_options:
            col_search, col_tab = st.columns([4, 1])
            with col_tab:
                tab_pressed = st.button("⭾ Tab", key="tab_complete_btn", 
                                       help="Auto-complete to next matching field",
                                       use_container_width=True)
            
            # If tab was pressed, cycle through matches
            if tab_pressed and filtered_paths:
                # Get the next match in the cycle
                next_index = st.session_state.tab_completion_index % len(filtered_paths)
                next_path = filtered_paths[next_index]
                
                # Update search text to the selected path
                st.session_state.field_search_text = next_path
                st.session_state.selected_field_path = next_path
                st.session_state.tab_completion_index = next_index + 1
                st.rerun()
        
        # Show filtered results
        if filtered_options:
            # If a field is selected, show it prominently
            if st.session_state.selected_field_path and st.session_state.selected_field_path in field_paths_map:
                selected_elem = field_paths_map[st.session_state.selected_field_path]
                selected_display = f"{selected_elem['name']}  →  {selected_elem['path']}"
                
                # Show selected field at the top
                st.success(f"✓ **Selected:** {selected_elem['name']}")
                st.caption(f"Path: `{selected_elem['path']}`")
                
                field_path = selected_elem['path']
                field_name = selected_elem['name']
                selected_element = selected_elem
            else:
                # Show match count and filtered results
                st.caption(f"📋 Showing {len(filtered_options)} matching field(s)")
                
                selected_display = st.selectbox(
                    "Select from filtered results:",
                    filtered_options,
                    key="filtered_field_select",
                    label_visibility="collapsed"
                )
                
                # When user selects from dropdown, update the search text and selection
                if selected_display:
                    selected_element = field_elements_map[selected_display]
                    
                    # Check if user explicitly selected from dropdown (not just default first item)
                    if 'last_selected_display' not in st.session_state:
                        st.session_state.last_selected_display = None
                    
                    # If selection changed, update the search text and mark as selected
                    if st.session_state.last_selected_display != selected_display:
                        if st.button("✓ Confirm Selection", key="confirm_selection_btn", type="secondary"):
                            st.session_state.field_search_text = selected_element['path']
                            st.session_state.selected_field_path = selected_element['path']
                            st.session_state.last_selected_display = selected_display
                            st.rerun()
                    
                    field_path = selected_element['path']
                    field_name = selected_element['name']
                else:
                    field_path = None
                    field_name = None
                    selected_element = None
        else:
            st.warning(f"⚠️ No fields match '{search_text}'. Try a different search term.")
            field_path = None
            field_name = None
            selected_element = None
    
    with col2:
        field_type = st.radio(
            "Field Type", 
            ["Permanent Value", "Variable (Changes Each Time)"], 
            key="field_type_radio",
            help="Permanent: Value stored in template. Variable: Enter value when generating XML."
        )
    
    # Display selected field info and metadata inputs only if a field is selected
    if field_path and selected_element:
        st.info(f"**Selected:** {field_name}  |  **Full Path:** `{field_path}`  |  **Type:** {selected_element['type']}")
        
        # Add description and alias fields
        st.markdown("##### 📝 Field Metadata (Optional)")
        col1, col2 = st.columns(2)
        
        # Get values from session state (will be empty after clearing)
        alias_value = st.session_state.get('temp_field_alias', '')
        description_value = st.session_state.get('temp_field_description', '')
        
        with col1:
            field_alias = st.text_input(
                "Alias (Display Name)",
                value=alias_value,
                key="field_alias_input",
                placeholder="e.g., Customer Full Name",
                help="Optional: A friendly name to display instead of the field name"
            )
        
        with col2:
            field_description = st.text_input(
                "Description",
                value=description_value,
                key="field_description_input",
                placeholder="e.g., The customer's complete legal name",
                help="Optional: A description to help users understand what this field is for"
            )
        
        # Store current values in session state
        st.session_state.temp_field_alias = field_alias
        st.session_state.temp_field_description = field_description
        
        # Add button
        col1, col2, col3 = st.columns([1, 1, 2])
        with col1:
            add_button = st.button("Add Field →", use_container_width=True, type="primary")
    else:
        add_button = False
        field_alias = ''
        field_description = ''
    
    # Handle adding field
    if add_button:
        # Create field metadata dictionary
        field_metadata = {
            'alias': field_alias if field_alias else None,
            'description': field_description if field_description else None
        }
        
        if field_type == "Permanent Value":
            # Show input for permanent value
            st.session_state.adding_permanent_field = field_path
            st.session_state.adding_permanent_field_metadata = field_metadata
            # Clear all inputs and selection state
            st.session_state.field_search_text = ''
            st.session_state.selected_field_path = None
            st.session_state.tab_completion_index = 0
            st.session_state.temp_field_alias = ''
            st.session_state.temp_field_description = ''
            if 'last_selected_display' in st.session_state:
                st.session_state.last_selected_display = None
            st.rerun()
        else:
            # Add variable field with metadata
            if field_path not in st.session_state.variable_fields:
                st.session_state.variable_fields[field_path] = field_metadata
                # Clear all inputs and selection state
                st.session_state.field_search_text = ''
                st.session_state.selected_field_path = None
                st.session_state.tab_completion_index = 0
                st.session_state.temp_field_alias = ''
                st.session_state.temp_field_description = ''
                if 'last_selected_display' in st.session_state:
                    st.session_state.last_selected_display = None
                st.success(f"✅ Added variable field: {field_name} ({field_path})")
                st.rerun()
            else:
                st.warning(f"⚠️ Field already added: {field_name}")
    
    # Handle permanent field value input
    if hasattr(st.session_state, 'adding_permanent_field'):
        st.markdown("---")
        field_path = st.session_state.adding_permanent_field
        field_metadata = st.session_state.adding_permanent_field_metadata
        
        # Find the field name from the path
        field_name = field_path.split('/')[-1]
        
        st.markdown(f"#### 💾 Enter Permanent Value")
        st.caption(f"Field: **{field_name}** | Path: `{field_path}`")
        
        permanent_value = st.text_input(
            "Value:", 
            key="permanent_value_input",
            placeholder="Enter the value that will be used every time..."
        )
        
        col1, col2 = st.columns([1, 4])
        with col1:
            if st.button("✅ Confirm", use_container_width=True):
                st.session_state.permanent_fields[field_path] = {
                    'value': permanent_value,
                    'alias': field_metadata['alias'],
                    'description': field_metadata['description']
                }
                del st.session_state.adding_permanent_field
                del st.session_state.adding_permanent_field_metadata
                # Clear all inputs and selection state for next field entry
                st.session_state.field_search_text = ''
                st.session_state.selected_field_path = None
                st.session_state.tab_completion_index = 0
                st.session_state.temp_field_alias = ''
                st.session_state.temp_field_description = ''
                if 'last_selected_display' in st.session_state:
                    st.session_state.last_selected_display = None
                st.success(f"✅ Added permanent field: {field_name}")
                st.rerun()
        with col2:
            if st.button("❌ Cancel", use_container_width=True):
                del st.session_state.adding_permanent_field
                del st.session_state.adding_permanent_field_metadata
                # Clear all inputs and selection state
                st.session_state.field_search_text = ''
                st.session_state.selected_field_path = None
                st.session_state.tab_completion_index = 0
                st.session_state.temp_field_alias = ''
                st.session_state.temp_field_description = ''
                if 'last_selected_display' in st.session_state:
                    st.session_state.last_selected_display = None
                st.rerun()
    
    # Display current template configuration
    st.markdown("---")
    st.subheader("📄 Current Template Configuration")
    
    # Show permanent fields
    if st.session_state.permanent_fields:
        st.markdown("##### 📌 Permanent Fields (Fixed Values)")
        for field_path, field_info in list(st.session_state.permanent_fields.items()):
            field_name = field_path.split('/')[-1]
            
            # Handle both old format (string) and new format (dict)
            if isinstance(field_info, str):
                field_value = field_info
                field_alias = None
                field_description = None
            else:
                field_value = field_info.get('value', '')
                field_alias = field_info.get('alias')
                field_description = field_info.get('description')
            
            # Create display name
            display_name = field_alias if field_alias else field_name
            title = f"🔹 {display_name}"
            if field_alias:
                title += f" ({field_name})"
            
            with st.expander(title, expanded=False):
                st.text(f"Path: {field_path}")
                st.text(f"Value: {field_value}")
                if field_alias:
                    st.text(f"Alias: {field_alias}")
                if field_description:
                    st.text(f"Description: {field_description}")
                if st.button(f"🗑️ Remove", key=f"remove_perm_{field_path}"):
                    del st.session_state.permanent_fields[field_path]
                    st.rerun()
    else:
        st.info("No permanent fields added yet.")
    
    st.markdown("")
    
    # Show variable fields
    if st.session_state.variable_fields:
        st.markdown("##### 🔄 Variable Fields (Enter at Generation Time)")
        for field_path, field_info in list(st.session_state.variable_fields.items()):
            field_name = field_path.split('/')[-1]
            
            # Handle both old format (no metadata) and new format (dict with metadata)
            if isinstance(field_info, dict):
                field_alias = field_info.get('alias')
                field_description = field_info.get('description')
            else:
                field_alias = None
                field_description = None
            
            # Create display name
            display_name = field_alias if field_alias else field_name
            title = f"🔹 {display_name}"
            if field_alias:
                title += f" ({field_name})"
            
            with st.expander(title, expanded=False):
                st.text(f"Path: {field_path}")
                if field_alias:
                    st.text(f"Alias: {field_alias}")
                if field_description:
                    st.text(f"Description: {field_description}")
                st.caption("Value will be entered when generating XML")
                if st.button(f"🗑️ Remove", key=f"remove_var_{field_path}"):
                    del st.session_state.variable_fields[field_path]
                    st.rerun()
    else:
        st.info("No variable fields added yet.")
    
    # Save template button
    st.markdown("---")
    
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        if st.button("💾 Save Template", type="primary", use_container_width=True):
            success = TemplateManager.save_template(
                selected_xsd,
                template_name,
                st.session_state.permanent_fields,
                st.session_state.variable_fields
            )
            if success:
                st.success(f"✅ Template '{template_name}' saved successfully!")
                st.balloons()


def generate_xml_page(selected_xsd: str):
    """Page for generating XML from templates."""
    st.header("🚀 Generate XML from Template")
    st.caption(f"Using schema: **{selected_xsd}**")
    
    templates = TemplateManager.list_templates(selected_xsd)
    
    if not templates:
        st.warning("⚠️ No templates available for this XSD. Please create a template first.")
        st.info("💡 Go to 'Create/Edit Template' to create a new template.")
        return
    
    selected_template = st.selectbox("Select Template", templates)
    
    if not selected_template:
        return
    
    template_data = TemplateManager.load_template(selected_xsd, selected_template)
    
    if not template_data:
        st.error("❌ Error loading template.")
        return
    
    st.markdown("---")
    
    # Show template information
    with st.expander("📋 Template Information", expanded=False):
        st.text(f"XSD File: {template_data.get('xsd_file', 'N/A')}")
        st.text(f"Permanent Fields: {len(template_data.get('permanent_fields', {}))}")
        st.text(f"Variable Fields: {len(template_data.get('variable_fields', []))}")
        if 'created_at' in template_data:
            st.text(f"Created: {template_data['created_at']}")
    
    # Collect variable values
    variable_values = {}
    variable_fields = template_data.get('variable_fields', {})
    
    if variable_fields:
        st.subheader("📝 Enter Variable Values")
        st.markdown("*These values will be included in the generated XML:*")
        
        # Handle both old format (list) and new format (dict)
        if isinstance(variable_fields, list):
            # Old format compatibility
            fields_to_process = {path: {} for path in variable_fields}
        else:
            fields_to_process = variable_fields
        
        for field_path, field_info in fields_to_process.items():
            field_name = field_path.split('/')[-1]
            
            # Get alias and description if available
            field_alias = field_info.get('alias') if isinstance(field_info, dict) else None
            field_description = field_info.get('description') if isinstance(field_info, dict) else None
            
            # Create label - use alias if available, otherwise use field name
            if field_alias:
                label = f"**{field_alias}** ({field_name})"
            else:
                label = f"**{field_name}**"
            
            # Create help text with path and description
            help_parts = [f"Path: {field_path}"]
            if field_description:
                help_parts.append(field_description)
            help_text = " | ".join(help_parts)
            
            value = st.text_input(
                label,
                key=f"var_{field_path}",
                help=help_text,
                placeholder=field_description if field_description else f"Enter {field_name}..."
            )
            variable_values[field_path] = value
    else:
        st.info("ℹ️ This template has no variable fields. All values are permanent.")
    
    # Show permanent fields
    permanent_fields = template_data.get('permanent_fields', {})
    
    if permanent_fields:
        st.markdown("---")
        with st.expander("📌 View Permanent Fields (Auto-Filled)", expanded=False):
            for field_path, field_info in permanent_fields.items():
                field_name = field_path.split('/')[-1]
                
                # Handle both old format (string value) and new format (dict)
                if isinstance(field_info, str):
                    field_value = field_info
                    field_alias = None
                    field_description = None
                else:
                    field_value = field_info.get('value', '')
                    field_alias = field_info.get('alias')
                    field_description = field_info.get('description')
                
                # Display with alias if available
                if field_alias:
                    st.text(f"{field_alias} ({field_name}): {field_value}")
                else:
                    st.text(f"{field_name}: {field_value}")
                
                st.caption(f"  Path: {field_path}")
                if field_description:
                    st.caption(f"  Description: {field_description}")
                st.markdown("")
    
    # Generate XML button
    st.markdown("---")
    
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        if st.button("🔨 Generate XML", type="primary", use_container_width=True):
            xsd_path = os.path.join(XSD_DIR, selected_xsd)
            generator = XMLGenerator(xsd_path)
            
            try:
                xml_output = generator.generate_xml(template_data, variable_values)
                
                st.success("✅ XML Generated Successfully!")
                st.balloons()
                
                # Display XML
                st.markdown("---")
                st.subheader("📄 Generated XML")
                st.code(xml_output, language='xml')
                
                # Download button
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"{selected_template.replace(' ', '_')}_{timestamp}.xml"
                
                st.download_button(
                    label="📥 Download XML",
                    data=xml_output,
                    file_name=filename,
                    mime="application/xml",
                    use_container_width=True
                )
            
            except Exception as e:
                st.error(f"❌ Error generating XML: {str(e)}")
                st.exception(e)


if __name__ == "__main__":
    main()